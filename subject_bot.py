"""Subject bots: one config-driven bot per subject (see subjects.json).
Every question is drafted by one model, then answered BLIND by a second model.
It is kept only when both models agree on the answer. Nothing here can stop the daily update."""
import json, os, random, re, sys, hashlib
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HERE, "subjects.json")
PENDING = os.path.join(HERE, "review", "pending.json")


def _providers():
    p = []
    if os.environ.get("GEMINI_API_KEY"): p.append("gemini")
    if os.environ.get("GROQ_API_KEY"): p.append("groq")
    if os.environ.get("ANTHROPIC_API_KEY"): p.append("anthropic")
    return p


def _ask(upd, prompt, provider):
    """Call one named provider by temporarily hiding the other keys."""
    names = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
    saved = {k: os.environ.get(k) for k in names.values()}
    try:
        for v in names.values():
            if v != names[provider]:
                os.environ.pop(v, None)
        out = upd.call_llm(prompt)
        if not out:
            raise RuntimeError("%s returned no text" % provider)
        return out
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


DOWN = set()   # providers that failed during this run are not tried again


def ask_any(upd, prompt, order, log=print):
    """Try providers in order, skipping any that already failed in this run. Returns (text, provider)."""
    last = None
    for p in order:
        if p in DOWN:
            continue
        try:
            return _ask(upd, prompt, p), p
        except Exception as e:
            DOWN.add(p)
            last = e
            log("subject bots: %s is unavailable for this run (%s)" % (p, str(e)[:90].replace("\n", " ")))
    raise RuntimeError("no AI provider available: %s" % (str(last)[:90] if last else "all marked down"))


def _json_list(text):
    if not text:
        return []
    t = re.sub(r"```(?:json)?", "", text)
    a, b = t.find("["), t.rfind("]")
    if a < 0 or b < 0:
        return []
    try:
        x = json.loads(t[a:b + 1])
        return x if isinstance(x, list) else []
    except Exception:
        return []


def draft(upd, s, n, avoid, order, log=print):
    topic_line = "Spread the questions across these topics: " + json.dumps(s["topics"]) if s["topics"] else ""
    p = ("You write multiple-choice questions for Indian government-job and entrance exam preparation.\n"
         "Subject: %s. Scope: %s.\n%s\n"
         "Write %d NEW questions. Rules: only well-established facts that do not change; no 'all of the above'; "
         "four clearly different options of SIMILAR LENGTH (the correct one must not be the longest); exactly one correct; a one or two sentence explanation. "
         "If you are not sure of a fact, skip that question. Do not repeat these existing questions: %s\n"
         'Reply with ONLY a JSON list: [{"q":"","options":["","","",""],"answer":0,"explain":"","topic":""}]. '
         '"answer" is the index 0-3 of the correct option and "topic" must be one of the given topics.'
         % (s["name"], s["brief"], topic_line, n, json.dumps(avoid[-12:])))
    text, used = ask_any(upd, p, order, log)
    return _json_list(text), used


def _blind_prompt(items):
    qs = [{"n": i, "q": m["q"], "options": m["options"]} for i, m in enumerate(items)]
    return ("Answer each multiple-choice question. Reply with ONLY a JSON list of objects "
            '[{"n":0,"answer":0}] where answer is the index (0-3) of the correct option, or -1 if you are not sure.\n'
            + json.dumps(qs, ensure_ascii=False))


def _parse_blind(text, n):
    """The second model's answers, read WITHOUT it seeing the key. A list of ints (None when missing)."""
    out = {}
    for r in _json_list(text):
        try:
            out[int(r["n"])] = int(r["answer"])
        except Exception:
            pass
    return [out.get(i) for i in range(n)]


def run(upd, data, today, log=print):
    """Returns the list of new questions to publish; review-mode ones go to review/pending.json."""
    cfg = json.load(open(CFG, encoding="utf-8"))
    prov = _providers()
    if not prov:
        log("subject bots: no API key, skipped")
        return []
    DOWN.clear()
    order = [p for p in ("groq", "gemini", "anthropic") if p in prov]   # Groq first: steadier on the free tier
    p2 = True if len(prov) > 1 else None
    on = [s for s in cfg["subjects"] if s.get("enabled")]
    day = datetime.fromisoformat(today).toordinal()
    rnd = random.Random(day)
    rnd.shuffle(on)
    seen_q = [m["q"] for m in data.get("mcqs", [])]
    try:
        bt = open(getattr(upd, "BANK_JS", os.path.join(HERE, "bank.js")), encoding="utf-8").read()
        seen_q += [m["q"] for m in json.loads(bt[bt.index("{"):bt.rindex("}") + 1])["mcqs"]]
    except Exception:
        pass
    budget = int(cfg.get("daily_total", 18))
    fresh, pending = [], []
    stats = {}
    for s in on:
        if budget <= 0:
            break
        n = min(int(s.get("quota", 2)), budget)
        try:
            raw, p1 = draft(upd, s, n + 2, seen_q[-40:], order, log)
        except Exception as e:
            log("subject bot %s draft failed: %s" % (s["name"], e)); continue
        log("subject bot %s: model returned %d draft(s)" % (s["name"], len(raw)))
        items = []
        for r in raw:
            try:
                opts = [str(x).strip() for x in r["options"]]; ans = int(r["answer"])
                q = str(r["q"]).strip(); ex = str(r.get("explain", "")).strip()
                if len(opts) != 4 or not 0 <= ans < 4: continue
                if not upd.good_mcq(q, opts, ans, ex): continue
                if upd.too_similar(q, seen_q): continue
                key = opts[ans]; rr = random.Random(hashlib.md5(q.encode()).hexdigest()); rr.shuffle(opts)
                topic = r.get("topic") if r.get("topic") in s["topics"] else (s["topics"][0] if s["topics"] else "")
                m = {"id": "a" + hashlib.sha1(q.encode()).hexdigest()[:10], "date": today, "subject": s["name"],
                     "exams": s["exams"], "q": q, "options": opts, "answer": opts.index(key), "explain": ex,
                     "topic": topic, "sourceUrl": "", "verified": False, "draft": True}
                if upd.valid_mcq(m): items.append(m)
            except Exception:
                continue
        log("subject bot %s: %d passed the quality filter" % (s["name"], len(items)))
        if not items:
            continue
        # cross-check by a second, independent model (blind)
        others = [p for p in order if p != p1]
        try:
            if not others:
                raise RuntimeError("no second model")
            text, checker = ask_any(upd, _blind_prompt(items), others, log)
            blind = _parse_blind(text, len(items))
        except Exception as e:
            log("subject bot %s cross-check failed (%s); nothing published" % (s["name"], e))
            if all(o in DOWN for o in others):
                log("subject bots: no second model reachable, stopping for today"); break
            continue
        kept = [m for m, b in zip(items, blind) if b == m["answer"]][: s.get("quota", 2)]
        label = "AI-drafted, cross-checked by a second model, unverified" if p2 else "AI-drafted, single-model check, unverified"
        for m in kept:
            m["source"] = label
            seen_q.append(m["q"])
        stats[s["name"]] = "%d/%d agreed" % (len(kept), len(items))
        if s.get("mode") == "review":
            pending += kept
        else:
            if p2:           # without a second model nothing is auto-published
                fresh += kept; budget -= len(kept)
            else:
                pending += kept
    if pending:
        os.makedirs(os.path.dirname(PENDING), exist_ok=True)
        old = []
        try: old = json.load(open(PENDING, encoding="utf-8"))
        except Exception: pass
        have = {m["id"] for m in old}
        json.dump(old + [m for m in pending if m["id"] not in have], open(PENDING, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("subject bots: %d published, %d to review. %s" % (len(fresh), len(pending), stats))
    return fresh
