#!/usr/bin/env python3
"""Job drafts bot (stage 2 after watch.py). Run by GitHub Actions, or by hand: python3 jobbot.py

What it does, in order:
  1. Reads watch/notices.json (new notice links that watch.py found on the official sites).
  2. Keeps only recent recruitment / exam / admit-card / extension / corrigendum items.
  3. Downloads each notice (a PDF, or a web page), turns it into plain text (pdftotext from poppler).
  4. Asks a free AI model (Gemini or Groq, through update.call_llm) to copy out the facts as JSON.
  5. Checks the facts (dates, missing fields, already in the Jobs tab) and attaches flags.
  6. Sends ONE draft row per notice to a private "Drafts" tab of the Google Sheet, through the Apps Script receiver.

It never publishes anything. Neeraj reads each draft against the official notice and copies the good ones into Jobs / Watch.
Nothing is stored in this public repo except a list of hashes of notices already handled (watch/jobbot_state.json).
Environment: GEMINI_API_KEY and/or GROQ_API_KEY (already set for the other bots), DRAFTS_URL, DRAFTS_TOKEN.
Without DRAFTS_URL it runs as a dry run: prints the drafts and changes nothing.
"""
import csv, hashlib, io, json, os, re, ssl, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
NOTICES = os.path.join(ROOT, "watch", "notices.json")
STATE = os.path.join(ROOT, "watch", "jobbot_state.json")
IST = timezone(timedelta(hours=5, minutes=30))
MAX_PER_RUN = int(os.environ.get("JOBBOT_MAX", "10"))     # keeps us inside the free AI limits
LOOKBACK_DAYS = int(os.environ.get("JOBBOT_DAYS", "10"))
MAX_TRIES = 3
PAUSE = float(os.environ.get("JOBBOT_PAUSE", "6"))        # seconds between AI calls (free tiers allow about 10 a minute)
JOBS_CSV = os.environ.get("JOBS_CSV_URL", "https://docs.google.com/spreadsheets/d/e/2PACX-1vT0Ye1p0bA6xewAvGMsDeMatNnrcYjVbm5Ne-pErkoCzDIdO8OkTMPdYZlXVsZsH1Wx2cW4BlzcGXtt/pub?gid=2110181966&single=true&output=csv")
UA = {"User-Agent": "Mozilla/5.0 (compatible; notice-reader; +https://tcs-avi.github.io)", "Accept": "*/*"}

WANT = re.compile(r"(advertis|recruit|vacanc|engagement|walk-?in|invit|posts?\b|extension|extended|corrigendum|last date|admit card|"
                  r"exam|schedule|date ?sheet|interview|notification|apprentice|faculty|professor|officer)", re.I)
SKIP = re.compile(r"(result|answer key|merit|cut-?off|score|counsell?ing|tender|quotation|auction|holiday|transfer|seniority|syllabus|"
                  r"login|studentlogin|gazette notification of rules|pension|life cert|inclement weather|my nta profile)", re.I)
SKIP_SOURCE = re.compile(r"(JKBOTE|GGSIPU|IP Univ|AMU|Jamia|JNU|IGNOU|AILET|JIPMER)", re.I)   # student-exam or out-of-region sources
TYPES = ["New advertisement", "Last date extended", "Corrigendum", "Exam date", "Admit card", "Other"]


# ---------- downloading and reading ----------
def fetch_bytes(url, limit=15_000_000):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE   # many government sites have broken certificates
    url = urllib.parse.quote(url, safe=":/?&=%#+;,@!$'()*~[]")   # notice links often contain spaces
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40, context=ctx) as r:
        return r.read(limit), (r.headers.get("Content-Type") or "")


class TextOnly(HTMLParser):
    def __init__(s):
        super().__init__(); s.out = []; s.skip = 0
    def handle_starttag(s, tag, a):
        if tag in ("script", "style", "noscript"): s.skip += 1
    def handle_endtag(s, tag):
        if tag in ("script", "style", "noscript") and s.skip: s.skip -= 1
    def handle_data(s, d):
        if not s.skip: s.out.append(d)


def to_text(raw, ctype):
    """Plain text from a PDF or an HTML page. Returns (text, how)."""
    if raw[:5] == b"%PDF-" or "pdf" in ctype.lower():
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(raw); path = f.name
        try:
            p = subprocess.run(["pdftotext", "-layout", "-l", "12", path, "-"], capture_output=True, timeout=90)
            txt = p.stdout.decode("utf-8", "replace")
        except Exception as e:
            txt = ""; print("[warn] pdftotext failed:", str(e)[:100], file=sys.stderr)
        finally:
            try: os.remove(path)
            except OSError: pass
        return clean(txt), "pdf"
    p = TextOnly()
    try: p.feed(raw.decode("utf-8", "replace"))
    except Exception: pass
    return clean(" ".join(p.out)), "page"


def clean(t):
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    t = t.strip()
    return t if len(t) <= 30000 else t[:24000] + "\n...\n" + t[-6000:]   # the dates and fees are usually at the start or the end


# ---------- asking the AI ----------
PROMPT = """You read an official Indian government or bank recruitment/exam notice and copy out facts for a job-help website in Jammu and Kashmir.
Today is {today}. The notice was found on the website of: {site}. The link text was: {title}

RULES
- Copy only what the text says. If something is not stated, use null. NEVER guess, calculate or fill in from memory.
- Dates as YYYY-MM-DD. Money exactly as written (for example "Rs 600 (SC/ST Rs 500)"). Numbers exactly as written.
- "type" must be one of: {types}.
- "summary": one plain sentence (under 200 characters) saying what this notice is.
- "flags": a list of short warnings for the human checker: anything unclear, two different dates for the same thing, text that looks cut off or scrambled, or facts you could not find.
- "relevant_for_jk": true if people in Jammu and Kashmir could apply or are affected, otherwise false.
- Output ONLY one JSON object, no other words, with exactly these keys:
type, title, organization, post, vacancies, qualification, last_date, opens_on, fee, age_limit, pay, advt_no, exam_date, notice_date, summary, flags, relevant_for_jk

NOTICE TEXT
{text}
"""


def ask_ai(prompt):
    from update import call_llm          # the same free Gemini/Groq helper the other bots use
    return call_llm(prompt)


def parse_json(txt):
    txt = (txt or "").strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S).strip()
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b < a: raise ValueError("no JSON in the AI answer")
    return json.loads(txt[a:b + 1])


# ---------- checking ----------
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check(d, today):
    flags = [str(f)[:160] for f in (d.get("flags") or []) if f][:6]
    if d.get("type") not in TYPES: d["type"] = "Other"
    for k in ("last_date", "opens_on", "exam_date", "notice_date"):
        v = d.get(k)
        if v in ("", "null", "None"): d[k] = v = None
        if v and not ISO.match(str(v)):
            flags.append(f"{k} is not a clear date: {str(v)[:40]}"); d[k] = None
        elif v:
            try: datetime.strptime(v, "%Y-%m-%d")
            except ValueError: flags.append(f"{k} is not a real date: {v}"); d[k] = None
    if d.get("last_date") and d["last_date"] < today and d["type"] in ("New advertisement", "Last date extended"):
        flags.append("Last date has already passed")
    if d["type"] == "New advertisement":
        miss = [k for k in ("post", "last_date", "qualification") if not d.get(k)]
        if miss: flags.append("Not found in the notice: " + ", ".join(miss))
    if d.get("relevant_for_jk") is False: flags.append("May not concern J&K candidates")
    core = ["post", "last_date", "qualification", "advt_no"] if d["type"] == "New advertisement" else ["last_date", "exam_date", "notice_date"]
    got = sum(1 for k in core if d.get(k))
    conf = "High" if got >= len(core) - 1 and len(flags) <= 1 else "Medium" if got >= 2 else "Low"
    return flags, conf


def load_jobs_index():
    """Advertisement numbers and titles already in the Jobs tab (it is published), so we can flag duplicates."""
    try:
        raw, _ = fetch_bytes(JOBS_CSV, 2_000_000)
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8", "replace"))))
    except Exception as e:
        print("[info] could not read the Jobs tab for duplicate check:", str(e)[:80]); return set(), set()
    advt, titles = {}, set()
    for i, r in enumerate(rows[1:], 2):
        if len(r) > 12 and r[12].strip():
            advt[re.sub(r"[^a-z0-9]", "", r[12].lower())] = (i, (r[0] if r else "")[:50], (r[5] if len(r) > 5 else "").strip()[:10])
        if r and r[0].strip(): titles.add(re.sub(r"[^a-z0-9]", "", r[0].lower())[:60])
    return advt, titles


def advt_key(text):
    """'Advt No. 11 of 2026 (Item 265)' -> '11of2026', so 1 of 2026 never matches 11 of 2026."""
    m = re.search(r"(\d{1,3})\s*(?:/|of)\s*(20\d\d)", text or "", re.I)
    return f"{int(m.group(1))}of{m.group(2)}" if m else None


def already_listed(d, idx):
    advt, titles = idx
    a = re.sub(r"[^a-z0-9]", "", (d.get("advt_no") or "").lower())
    ak = advt_key(d.get("advt_no"))
    if len(a) >= 6 and any(((ak == advt_key(x)) if (ak and advt_key(x)) else (a in x or x in a)) for x in advt if len(x) >= 6): return True
    t = re.sub(r"[^a-z0-9]", "", (d.get("title") or "").lower())[:60]
    return len(t) >= 20 and t in titles


def link_to_listed(d, idx):
    """If this notice is about an advertisement already in Jobs, say which row and whether the last date differs."""
    advt = idx[0]
    a = re.sub(r"[^a-z0-9]", "", (d.get("advt_no") or "").lower())
    if len(a) < 6: return None
    ak = advt_key(d.get("advt_no"))
    for x, (row, title, last) in advt.items():
        xk = advt_key(x)
        hit = (ak == xk) if (ak and xk) else (a in x or x in a)
        if len(x) >= 6 and hit:
            msg = f"Matches Jobs row {row} ({title})"
            if d.get("last_date") and last and d["last_date"] != last:
                msg += f": notice says last date {d['last_date']}, sheet says {last}. CHECK AND UPDATE"
            return msg
    return None


# ---------- sending ----------
def post(url, payload):
    body = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "text/plain;charset=utf-8", "User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=60) as r:       # Apps Script answers with a redirect to the JSON; urllib follows it
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def lid(u): return hashlib.md5(u.encode()).hexdigest()[:14]


def load_relay(url, token):
    """New notice links found by the Apps Script relay (Google's servers can open sites that block GitHub). Same shape as notices.json."""
    try:
        q = url + ("&" if "?" in url else "?") + "kind=relay&days=%d&token=%s" % (LOOKBACK_DAYS, urllib.parse.quote(token))
        with urllib.request.urlopen(urllib.request.Request(q, headers={"User-Agent": UA["User-Agent"]}), timeout=60) as r:
            res = json.loads(r.read().decode("utf-8", "replace") or "{}")
        return res.get("rows", []) if res.get("ok") else []
    except Exception as e:
        print("[info] relay not available:", str(e)[:90]); return []


def main():
    today = datetime.now(IST).date().isoformat()
    url, token = os.environ.get("DRAFTS_URL"), os.environ.get("DRAFTS_TOKEN")
    dry = not (url and token)
    notices = json.load(open(NOTICES, encoding="utf-8")) if os.path.exists(NOTICES) else []
    if not dry:
        have = {n.get("h") for n in notices}
        extra = [r for r in load_relay(url, token) if r.get("h") and r["h"] not in have]
        print(f"relay links added: {len(extra)}")
        notices = notices + extra
    st = json.load(open(STATE)) if os.path.exists(STATE) else {"done": [], "tries": {}}
    done, tries = set(st.get("done", [])), st.get("tries", {})
    cutoff = (datetime.now(IST).date() - timedelta(days=LOOKBACK_DAYS)).isoformat()
    todo = []
    for n in notices:
        h, t = n.get("h", ""), n.get("t", "")
        if n.get("d", "") < cutoff or lid(h) in done or not h.startswith("http"): continue
        if SKIP_SOURCE.search(str(n.get("n",""))) or SKIP.search(t) or SKIP.search(h) or not WANT.search(t): continue
        todo.append(n)
    skipped_over = max(0, len(todo) - MAX_PER_RUN)
    todo = todo[:MAX_PER_RUN]
    print(f"notices={len(notices)} to_read={len(todo)} (+{skipped_over} waiting for the next run) dry_run={dry}")
    idx = load_jobs_index() if todo else (set(), set())
    stats = {"read": 0, "drafts": 0, "duplicates": 0, "unreadable": 0, "errors": 0}
    errs = []
    for i, n in enumerate(todo):
        h, t = n["h"], n["t"]
        key = lid(h)
        try:
            raw, ctype = fetch_bytes(h)
            text, how = to_text(raw, ctype)
            if len(text) < (200 if how == "pdf" else 40):
                stats["unreadable"] += 1
                d = {"type": "Other", "title": t, "organization": n.get("n"), "summary": "Could not read this notice as text (probably a scanned picture). Open it and read it yourself.",
                     "flags": ["Unreadable file"], "relevant_for_jk": None}
                flags, conf = d["flags"], "Low"
            else:
                if i: time.sleep(PAUSE)
                d = parse_json(ask_ai(PROMPT.format(today=today, site=n.get("n", ""), title=t, types=", ".join(TYPES), text=text)))
                flags, conf = check(d, today)
                if already_listed(d, idx): flags.append("Already in the Jobs tab"); stats["duplicates"] += 1
                lk = link_to_listed(d, idx)
                if lk: flags.insert(0, lk)
            stats["read"] += 1
            row = {k: d.get(k) for k in ("type", "title", "organization", "post", "vacancies", "qualification", "last_date", "opens_on", "fee",
                                         "age_limit", "pay", "advt_no", "exam_date", "notice_date", "summary")}
            row.update({"found": today, "source": n.get("n", ""), "flags": flags, "confidence": conf, "link": h, "key": key})
            if dry:
                print(json.dumps(row, ensure_ascii=False, indent=1)); continue
            res = post(url, {"token": token, "kind": "draft", "draft": row})
            if not res.get("ok"): raise RuntimeError("receiver said: " + str(res)[:120])
            stats["drafts"] += 1; done.add(key)
        except Exception as e:
            stats["errors"] += 1; msg = f"{n.get('n')}: {str(e)[:110]}"; errs.append(msg); print("[warn]", msg, file=sys.stderr)
            tries[key] = tries.get(key, 0) + 1
            if tries[key] >= MAX_TRIES: done.add(key); errs.append(f"gave up after {MAX_TRIES} tries: {t[:60]}")
    if not dry:
        st = {"done": list(done)[-2500:], "tries": {k: v for k, v in tries.items() if k not in done}}
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(st, open(STATE, "w"))
        if todo or errs:
            try: post(url, {"token": token, "kind": "log", "log": {"when": today, "stats": stats, "waiting": skipped_over, "errors": errs[:8]}})
            except Exception as e: print("[warn] could not write the log:", str(e)[:100], file=sys.stderr)
    print("stats:", stats, "errors:", len(errs))
    if todo and stats["errors"] == len(todo): sys.exit(1)   # everything failed: make the workflow show red


if __name__ == "__main__":
    main()
