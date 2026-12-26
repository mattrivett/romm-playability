#!/usr/bin/env python3
"""Dolphin (Wii/GameCube) compat source: wiki.dolphin-emu.org API.

The wiki sits behind Anubis (proof-of-work anti-bot). The challenge page embeds
<script id="anubis_challenge">{"challenge":{"randomData":...,"difficulty":4,
"id":...}}</script>. We brute-force a nonce so sha512(randomData + nonce)
starts with `difficulty` zero bits, then GET
/.within.website/x/cmd/anubis/api/make-challenge?response=<nonce>&chall=<id>
which sets the access cookie. Then:
  /api?action=ratinglist&game=<title>  ->  {"ratinglist":[{"rating":"Great",...}]}

Ratings: Perfect / Great / Okay / Bad / Unplayable / No-Info.

Titles come from RomM caches (roms_wii.json / roms_ngc.json) so API volume is
bounded to what we might actually match. Output:
  cache/dolphin_ratings.json  {title: rating-or-error}
"""
import hashlib, http.cookiejar, json, os, re, sys, time
import urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://wiki.dolphin-emu.org"
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
NOPROXY.addheaders = [("User-Agent", "Mozilla/5.0 (X11; Linux x86_64; rv:132.0) Gecko/20100101 Firefox/132.0"),
                      ("Accept", "text/html,application/xhtml+xml,*/*")]
NOPROXY.add_handler(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with NOPROXY.open(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")

def solve_anubis():
    page = get(BASE + "/api?action=ratinglist&game=The+Legend+of+Zelda")
    m = re.search(r'<script id="anubis_challenge" type="application/json">(.*?)</script>', page, re.S)
    if not m:
        return True  # no challenge embedded -> already allowed
    c = json.loads(m.group(1))
    chal = c["challenge"] if "challenge" in c else c
    challenge_id = chal.get("id")
    random_data = chal["randomData"]
    difficulty = int(chal.get("difficulty", 4))
    nonce = 0
    t0 = time.time()
    while True:
        d = hashlib.sha512(f"{random_data}{nonce}".encode()).digest()
        need, i, ok = difficulty, 0, True
        while need >= 8:
            if d[i]: ok = False; break
            need -= 8; i += 1
        if ok and (need == 0 or (d[i] & (0xFF << (8 - need))) == 0):
            break
        nonce += 1
        if time.time() - t0 > 240:
            print("  anubis: PoW timeout"); return False
    qs = urllib.parse.urlencode({"response": str(nonce), "chall": challenge_id})
    try:
        out = get(BASE + "/.within.website/x/cmd/anubis/api/make-challenge?" + qs,
                  headers={"Accept": "application/json"})
    except urllib.error.HTTPError as e:
        print("  anubis make-challenge HTTP", e.code, e.read()[:200] if e.fp else ""); return False
    return "challenge" not in out.lower()

def fetch_rating(game_title):
    url = BASE + "/api?" + urllib.parse.urlencode({"action": "ratinglist", "game": game_title})
    try:
        body = get(url)
    except urllib.error.HTTPError as e:
        return None, f"http{e.code}"
    except Exception as e:
        return None, str(e)[:60]
    try:
        return json.loads(body), None
    except Exception:
        return None, "challenge" if "anubis" in body.lower() else "parse"

def main():
    titles = {}
    for f in ("roms_wii", "roms_ngc"):
        roms = json.load(open(f"{ROOT}/cache/{f}.json"))
        for r in roms:
            t = (r.get("name") or r.get("fs_name_no_ext") or "").strip()
            if t: titles.setdefault(t, r["id"])
    print("solving bot challenge...")
    if not solve_anubis():
        raise SystemExit("could not clear bot challenge")
    print("challenge cleared; probing")
    d, err = fetch_rating("The Legend of Zelda")
    print("probe:", "ok" if d else err,
          (d or {}).get("search", [""])[0] if isinstance(d, dict) else "")
    out, done = {}, 0
    for t in titles:
        d, err = fetch_rating(t)
        rating = None
        if isinstance(d, dict) and d.get("ratinglist"):
            rating = d["ratinglist"][0].get("rating")
        out[t] = rating if rating else (err or "no-info")
        done += 1
        if done % 25 == 0:
            print(f"  {done}/{len(titles)}", flush=True)
            json.dump(out, open(f"{ROOT}/cache/dolphin_ratings.json", "w"))
        time.sleep(0.4)
    json.dump(out, open(f"{ROOT}/cache/dolphin_ratings.json", "w"))
    from collections import Counter
    print("ratings:", dict(Counter(str(v).split("|")[0] for v in out.values())))

if __name__ == "__main__":
    main()
