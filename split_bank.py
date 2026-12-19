"""Splits bank.js into bank-core.js (loaded at start) and one small file per exam family (bank-t-<family>.js),
which the app loads only when someone opens that exam. bank.js stays the master copy used by the bots.
Run after bank.js changes: python3 split_bank.py"""
import json, re, os, glob
HERE = os.path.dirname(os.path.abspath(__file__))
TRACK = re.compile(r'^(Pharmacy|J&K|Health|Law|Teaching|Physical Education|School|Entrance|UPSC|ITI|Polytechnic|Engineering): ')
def is_track(m):
    return bool(TRACK.match(m.get("subject", ""))) or (len(m.get("exams", [])) == 1 and m["exams"][0] == "Pharmacy")
def slug(s): return re.sub(r'[^a-z0-9]', '', s.lower()) or "misc"
def fam(m):
    mt = TRACK.match(m.get("subject", ""))
    return slug(mt.group(1)) if mt else slug((m.get("exams") or ["misc"])[0])
def dump(var, obj):
    body = json.dumps(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), ensure_ascii=False)
    return body.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
s = open(os.path.join(HERE, "bank.js"), encoding="utf-8").read()
d = json.loads(s[s.index("{"):s.rindex("}") + 1])
core = [m for m in d["mcqs"] if not is_track(m)]
shards = {}
for m in d["mcqs"]:
    if is_track(m): shards.setdefault(fam(m), {"mcqs": [], "nat": []})["mcqs"].append(m)
for m in d.get("nat", []):
    shards.setdefault(fam(m), {"mcqs": [], "nat": []})["nat"].append(m)
for old in glob.glob(os.path.join(HERE, "bank-t-*.js")) + [os.path.join(HERE, "bank-tracks.js")]:
    if os.path.exists(old): os.remove(old)
manifest = {}
for f, sh in shards.items():
    items = sh["mcqs"] + sh["nat"]
    manifest[f] = {"n": len(sh["mcqs"]), "subs": sorted({m["subject"] for m in items}), "exams": sorted({e for m in items for e in m.get("exams", [])})}
    open(os.path.join(HERE, "bank-t-%s.js" % f), "w", encoding="utf-8").write('(window.CA_TR=window.CA_TR||{})[%s]=JSON.parse(%s);' % (json.dumps(f), dump(f, sh)))
head = "window.CA_TRMAP=%s;" % json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
open(os.path.join(HERE, "bank-core.js"), "w", encoding="utf-8").write(head + "window.CA_BANK=JSON.parse(%s);" % dump("CA_BANK", {"mcqs": core}))
print("core", len(core), {f: v["n"] for f, v in manifest.items()})
