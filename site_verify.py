#!/usr/bin/env python3
"""Run after a deploy: checks that the live site still serves /study and /apps/typing."""
import urllib.request, sys
H = "https://thecomputerservices-jakh.web.app"
bad = 0
for path, must in (("/", None), ("/study", "The Computer Services"), ("/apps/typing", "Touch"),
                   ("/study/sw.js", None), ("/apps/typing/sw.js", None),
                   ("/toolkit", "NKD Toolkit"), ("/toolkit/khatabot", None), ("/toolkit/khatabot/sw.js", None),
                   ("/toolkit/weatherwell", "WeatherWell"), ("/toolkit/weatherwell/sw.js", None)):
    try:
        r = urllib.request.urlopen(urllib.request.Request(H + path, headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"}), timeout=30)
        body = r.read(400000).decode("utf-8", "ignore")
        ok = r.status == 200 and (must is None or must in body)
        if path.endswith("sw.js"): ok = ok and bool(r.headers.get("Service-Worker-Allowed"))
    except Exception as e:
        ok = False
    print(("OK      " if ok else "PROBLEM ") + path)
    bad += (not ok)
print("All links are working." if not bad else "%d problem(s): run  firebase deploy  again, or send me this output." % bad)
sys.exit(1 if bad else 0)
