#!/usr/bin/env python3
"""Build the copy of the app that lives at https://thecomputerservices-jakh.web.app/study
Usage: python3 make_study.py OUT_DIR      (OUT_DIR becomes the contents of public/study)
The Firebase site uses cleanUrls and trailingSlash:false, so /study/ redirects to /study.
A <base href="/study/"> tag keeps every relative link working, and the service worker
is registered with scope "/study" so it also controls the page at /study."""
import os, re, shutil, sys
HOST = "thecomputerservices-jakh.web.app"
out = sys.argv[1]
if os.path.exists(out): shutil.rmtree(out)
os.makedirs(out)
root = os.path.dirname(os.path.abspath(__file__))
files = ["index.html","sw.js","manifest.webmanifest","data.js","feedback.js","reviewed.js","thoughts.js",
 "subjects.json","exams.json","hours.json","version.json","icon-192.png","icon-512.png","icon-maskable-512.png",
 "apple-touch-icon.png","logo.png","logo-anim.webp","logo-original.gif","calendar.html","digest.html","LICENSE.txt","FONT-LICENSE.txt"]
files += [f for f in os.listdir(root) if re.match(r"bank(-core|-t-[a-z0-9]+)?\.js$", f) and f != "bank.js"]
for f in files:
    if os.path.exists(os.path.join(root, f)): shutil.copy(os.path.join(root, f), out)
for d in ("fonts",):
    if os.path.isdir(os.path.join(root, d)): shutil.copytree(os.path.join(root, d), os.path.join(out, d))
def sub(path, pairs):
    s = open(path, encoding="utf-8").read()
    for a, b in pairs:
        assert a in s, (path, a)
        s = s.replace(a, b)
    open(path, "w", encoding="utf-8").write(s)
p = lambda n: os.path.join(out, n)
s = open(p("index.html"), encoding="utf-8").read()
s = s.replace("<head>", '<head><base href="/study/">', 1)
s = s.replace('navigator.serviceWorker.register("sw.js")', 'navigator.serviceWorker.register("sw.js",{scope:"/study"})')
s = s.replace("https://tcs-avi.github.io/", "https://%s/study/" % HOST).replace("tcs-avi.github.io", "%s/study" % HOST)
# the copy-guard compares location.hostname, so the allowed host must be the bare host name
s = s.replace('ok=["%s/study"' % HOST, 'ok=["%s"' % HOST)
assert 'ok=["%s","localhost"' % HOST in s, "copy guard host list not fixed"
s = s.replace('location.href="/touch/"', 'location.href="/apps/typing"')
assert 'location.href="/apps/typing"' in s
assert 'scope:"/study"' in s and '<base href="/study/">' in s
open(p("index.html"), "w", encoding="utf-8").write(s)
sub(p("manifest.webmanifest"), [('"start_url": "./"', '"id": "/study",\n "start_url": "/study"'), ('"scope": "./"', '"scope": "/study"')])
sub(p("sw.js"), [('["./", "index.html",', '["/study",'), ('caches.match("index.html")', 'caches.match("/study")')])
print("built", out, sum(len(f) for _,_,f in os.walk(out)), "files")
