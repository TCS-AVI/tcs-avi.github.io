#!/usr/bin/env python3
"""Build the Typing Practice (Touch) app for https://thecomputerservices-jakh.web.app/apps/typing
Usage: python3 make_typing.py OUT_DIR [SOURCE_DIR]
Without SOURCE_DIR it downloads the live files from tcs-toolkit.web.app (and keeps a copy in ~/typing-cache,
so it can be rebuilt later even if the old address is gone)."""
import os, re, shutil, sys, urllib.request
HOST = "thecomputerservices-jakh.web.app"
OLD = "https://tcs-toolkit.web.app"
FILES = ["index.html","sw.js","manifest.webmanifest","favicon.png","logo.png","icon-192.png","icon-512.png",
         "thoughts.js","feedback.js","LICENSE.txt","version.json"]
out = sys.argv[1]
src = sys.argv[2] if len(sys.argv) > 2 else None
cache = os.path.expanduser("~/typing-cache")
if src is None:
    os.makedirs(cache, exist_ok=True)
    for f in FILES + ["shield.js"]:
        url = OLD + ("/shield.js" if f == "shield.js" else "/touch/" + f)
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read()
            open(os.path.join(cache, f), "wb").write(data)
        except Exception as e:
            if not os.path.exists(os.path.join(cache, f)):
                sys.exit("could not download %s and no saved copy: %s" % (url, e))
            print("using saved copy of", f)
    src = cache
shield = os.path.join(src, "shield.js")
if not os.path.exists(shield):   # a source folder given by hand: shield.js sits one level up
    shield = os.path.join(src, "..", "shield.js")
if os.path.exists(out): shutil.rmtree(out)
os.makedirs(out)
for f in FILES:
    shutil.copy(os.path.join(src, f), out)
shutil.copy(shield, os.path.join(out, "shield.js"))
def edit(name, pairs):
    p = os.path.join(out, name); s = open(p, encoding="utf-8").read()
    for a, b in pairs:
        assert a in s, (name, a)
        s = s.replace(a, b)
    open(p, "w", encoding="utf-8").write(s)
NEW = "https://%s/apps/typing" % HOST
s = open(os.path.join(out, "index.html"), encoding="utf-8").read()
assert "<head>" in s
s = s.replace("<head>", '<head><base href="/apps/typing/">', 1)
s = s.replace('src="/shield.js"', 'src="shield.js"')
s = s.replace('<a href="/">All apps</a><a href="/diary/">Diary</a><a href="https://tcs-avi.github.io/" rel="noopener">Exam MCQs</a>',
              '<a href="/">Home</a><a href="/study">Exam MCQs</a>')
s = s.replace('ok=["tcs-toolkit.web.app",', 'ok=["%s","tcs-toolkit.web.app",' % HOST)
s = s.replace(OLD + "/touch/icon-512.png", NEW + "/icon-512.png").replace(OLD + "/touch/", NEW).replace(OLD + "/touch", NEW).replace("tcs-toolkit.web.app/touch", "%s/apps/typing" % HOST)
s = s.replace('a.textContent="tcs-toolkit.web.app"', 'a.textContent="%s/apps/typing"' % HOST)
s = s.replace('navigator.serviceWorker.register("sw.js")', 'navigator.serviceWorker.register("sw.js",{scope:"/apps/typing"})')
assert '<a href="/study">Exam MCQs</a>' in s and 'scope:"/apps/typing"' in s and 'ok=["%s"' % HOST in s
assert "tcs-toolkit.web.app/touch" not in s.replace('"tcs-toolkit.web.app",', "")
open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(s)
edit("manifest.webmanifest", [('"start_url": "./"', '"id": "/apps/typing",\n  "start_url": "/apps/typing"'), ('"scope": "./"', '"scope": "/apps/typing"')])
p = os.path.join(out, "sw.js"); w = open(p, encoding="utf-8").read()
w, n = re.subn(r'const V="touch-v\d+"', 'const V="typing-v1"', w)
assert n == 1, "cache name not found in sw.js"
open(p, "w", encoding="utf-8").write(w)
edit("sw.js", [('"./",', '"/apps/typing",'), ('caches.match("./index.html")', 'caches.match("/apps/typing")')])
print("built", out, len(os.listdir(out)), "files")
