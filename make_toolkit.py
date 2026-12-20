#!/usr/bin/env python3
"""Build NKD Toolkit for https://thecomputerservices-jakh.web.app/toolkit
Usage: python3 make_toolkit.py OUT_DIR [SOURCE_PUBLIC_DIR]
Without SOURCE_PUBLIC_DIR it downloads the live files listed in toolkit_files.txt from tcs-toolkit.web.app
(and keeps a copy in ~/toolkit-cache so it can be rebuilt even if the old address goes away).
Apps move one at a time: add a name to MOVED when it is ready. Apps not in MOVED still open at the old address."""
import os, re, shutil, sys, urllib.request
HOST = "thecomputerservices-jakh.web.app"
OLD = "https://tcs-toolkit.web.app"
NEWB = "https://%s/toolkit" % HOST
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_toolkit_list import MOVED               # apps that now live under /toolkit/<name>
APPS = ["diary", "enough", "khatabot", "ledgerbot", "weatherwell"]
here = os.path.dirname(os.path.abspath(__file__))
out = sys.argv[1]
src = sys.argv[2] if len(sys.argv) > 2 else None
files = [l.strip() for l in open(os.path.join(here, "toolkit_files.txt")) if l.strip()]
def wanted(f):
    top = f.split("/")[0]
    if f == "diary/fonts/caveat-latin-400-normal.woff2": return True      # the store pages use this font
    return top not in APPS or top in MOVED
files = [f for f in files if wanted(f)]
if src is None:
    cache = os.path.expanduser("~/toolkit-cache"); src = cache
    for f in files:
        dst = os.path.join(cache, f); os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            data = urllib.request.urlopen(urllib.request.Request(OLD + "/" + f, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read()
            open(dst, "wb").write(data)
        except Exception as e:
            if not os.path.exists(dst): sys.exit("could not download %s and no saved copy: %s" % (f, e))
            print("using saved copy of", f)
if os.path.exists(out): shutil.rmtree(out)
for f in files:
    d = os.path.join(out, f); os.makedirs(os.path.dirname(d), exist_ok=True)
    shutil.copy(os.path.join(src, f), d)
def read(p): return open(p, encoding="utf-8").read()
def write(p, s): open(p, "w", encoding="utf-8").write(s)
def app_url(name):            # where an app opens now
    if name == "touch": return "/apps/typing"
    return "/toolkit/" + name if name in MOVED else OLD + "/" + name + "/"
def fix_links(s):
    # 1. shared files and store pages that sit at the root of the old site
    s = re.sub(r'(href|src)="/(store\.css|favicon\.png|apple-touch-icon\.png|shield\.js|img/|apps/)', r'\1="/toolkit/\2', s)
    s = s.replace('href="/"', 'href="/toolkit"')
    # 2. canonical and sharing addresses
    s = re.sub(re.escape(OLD) + r'/apps/([a-z]+)/', lambda m: NEWB + "/apps/" + m.group(1), s)
    s = re.sub(re.escape(OLD) + r'/(?=[^"\'\s<])', NEWB + "/", s)     # .../logo.png, .../img/x.png
    s = re.sub(re.escape(OLD) + "/?", NEWB, s)                           # the bare address
    s = s.replace('href="https://tcs-avi.github.io/" rel="noopener"', 'href="/study" rel="noopener"')
    s = re.sub(r'src="/(diary|enough|khatabot|ledgerbot|weatherwell)/', lambda m: 'src="%s/' % ("/toolkit/" + m.group(1) if m.group(1) in MOVED else OLD + "/" + m.group(1)), s)
    # 3. last of all, the links that open an app (moved apps open here, the rest at the old address)
    s = re.sub(r'href="/(diary|enough|khatabot|ledgerbot|weatherwell|touch)/"', lambda m: 'href="%s"' % app_url(m.group(1)), s)
    return s
# the toolkit's home page (relative links, so it needs a base tag) and the store pages (absolute links)
p = os.path.join(out, "index.html"); s = fix_links(read(p))
assert "<head>" in s; s = s.replace("<head>", '<head><base href="/toolkit/">', 1); write(p, s)
for name in os.listdir(os.path.join(out, "apps")):
    p = os.path.join(out, "apps", name, "index.html"); write(p, fix_links(read(p)))
p = os.path.join(out, "store.css"); c = read(p)
assert "url(/diary/fonts/" in c; write(p, c.replace("url(/diary/fonts/", "url(/toolkit/diary/fonts/"))
# every moved app
for name in MOVED:
    base = "/toolkit/%s" % name
    p = os.path.join(out, name, "index.html"); s = fix_links(read(p))
    assert "<head>" in s; s = s.replace("<head>", '<head><base href="%s/">' % base, 1)
    n = len(re.findall(r"serviceWorker\.register\((['\"])sw\.js\1\)", s)); assert n == 1, (name, n)
    s = re.sub(r"serviceWorker\.register\((['\"])sw\.js\1\)", 'serviceWorker.register("sw.js",{scope:"%s"})' % base, s)
    write(p, s)
    p = os.path.join(out, name, "manifest.webmanifest"); m = read(p)
    m = re.sub(r'"id":\s*"[^"]*"', '"id": "%s"' % base, m); m = re.sub(r'"start_url":\s*"[^"]*"', '"start_url": "%s?source=pwa"' % base, m)
    m = re.sub(r'"scope":\s*"[^"]*"', '"scope": "%s"' % base, m); write(p, m)
    p = os.path.join(out, name, "sw.js"); w = read(p)
    w = w.replace('"./",', '"%s",' % base); w = w.replace('caches.match("./index.html")', 'caches.match("%s")' % base)
    write(p, w)
print("built", out, len(files), "files; apps moved:", ", ".join(MOVED) or "none")
