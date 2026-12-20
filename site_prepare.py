#!/usr/bin/env python3
"""Run before every deploy of ~/site (Cloud Shell). Makes sure the Study app (/study), Typing Practice
(/apps/typing), their firebase.json lines and the footer links on the landing pages are all in place.
Safe to run any number of times. Usage: python3 site_prepare.py [SITE_DIR]   (default ~/site)"""
import glob, json, os, re, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
site = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/site")
pub = os.path.join(site, "public")
def run(*a): subprocess.check_call([sys.executable, os.path.join(here, a[0])] + list(a[1:]))
os.makedirs(pub, exist_ok=True)
run("make_study.py", os.path.join(pub, "study"))
if not os.path.isfile(os.path.join(pub, "apps", "typing", "index.html")):
    run("make_typing.py", os.path.join(pub, "apps", "typing"))
    print("rebuilt /apps/typing")
# NKD Toolkit: rebuild when it is missing or when the list of moved apps changed
sys.path.insert(0, here)
import make_toolkit_list
moved = ",".join(make_toolkit_list.MOVED)
mark = os.path.join(pub, "toolkit", ".moved")
if not os.path.isfile(os.path.join(pub, "toolkit", "index.html")) or not os.path.isfile(mark) or open(mark).read().strip() != moved:
    run("make_toolkit.py", os.path.join(pub, "toolkit"))
    open(mark, "w").write(moved); print("rebuilt /toolkit with:", moved)
# 1. firebase.json: the offline-cache lines
p = os.path.join(site, "firebase.json")
d = json.load(open(p)) if os.path.exists(p) else {"hosting": {"public": "public"}}
h = d.setdefault("hosting", {}).setdefault("headers", [])
changed = False
lines = [("/study/sw.js", "/study"), ("/apps/typing/sw.js", "/apps/typing")] + [("/toolkit/%s/sw.js" % a, "/toolkit/%s" % a) for a in make_toolkit_list.MOVED]
for path, scope in lines:
    if not any(x.get("source") == path for x in h):
        h.insert(0, {"source": path, "headers": [{"key": "Service-Worker-Allowed", "value": scope}, {"key": "Cache-Control", "value": "no-cache"}]})
        changed = True; print("restored the", path, "line in firebase.json")
if changed: json.dump(d, open(p, "w"), indent=2)
# 2. footer links on the landing pages (top level pages only)
LI_STUDY = '<li><a href="/study">Free Study App</a></li>'
LI_TYPE = '<li><a href="/apps/typing">Typing Practice</a></li>'
LI_KIT = '<li><a href="/toolkit">NKD Toolkit</a></li>'
pat = re.compile(r'<li><a href="[^"]*"[^>]*>Free Study App</a></li>')
fixed = 0
for f in glob.glob(os.path.join(pub, "*.html")):
    s = open(f, encoding="utf-8").read(); o = s
    s = pat.sub(LI_STUDY, s)                       # also repairs a link that went back to the old address
    if "Free Study App" in s and "/apps/typing" not in s:
        s = s.replace(LI_STUDY, LI_STUDY + LI_TYPE, 1)
    if LI_TYPE in s and "/toolkit" not in s:
        s = s.replace(LI_TYPE, LI_TYPE + LI_KIT, 1)
    if s != o:
        open(f, "w", encoding="utf-8").write(s); fixed += 1
if fixed: print("repaired the Study / Typing / Toolkit footer links on", fixed, "pages")
print("site ready")
