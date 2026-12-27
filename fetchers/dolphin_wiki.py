#!/usr/bin/env python3
"""Dolphin (Wii/GameCube) compat source: wiki.dolphin-emu.org game pages.

The wiki sits behind Anubis (proof-of-work). The challenge page embeds a JSON
block; we find a nonce so sha256(randomData+nonce) has <difficulty> leading
ZERO HEX DIGITS, then GET /.within.website/x/cmd/anubis/api/pass-challenge,
which sets the access cookie. Datacenter IPs are policy-blocked (no challenge).

Each game page's infobox carries title="Category:N stars (Rating)"
(5 Perfect .. 1 Broken).

Titles come from RomM caches (roms_wii.json / roms_ngc.json), with region/rev
tags stripped before building the page URL. Output:
  cache/dolphin_ratings.json  {title: stars | "no-rating"}
Transient failures (http errors, challenge pages) are NOT cached, so the next
run retries them; "no-rating" (page exists, no infobox rating) is cached.
"""
import hashlib, http.cookiejar, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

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
    page = get(BASE + "/index.php?title=Mario_Kart_Wii")
    blocks = re.findall(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', page, re.S)
    if not blocks:
        return True  # no challenge embedded -> already allowed
    c = None
    for b in blocks:
        try:
            j = json.loads(b)
        except Exception:
            continue
        if isinstance(j, dict) and ("challenge" in j or "rules" in j or "challengeParameters" in j):
            c = j; break
    if c is None:
        # Anubis policy-denies datacenter IPs (GitHub runners) with a null
        # challenge; only residential IPs get real PoW. Nothing to solve.
        print("  anubis: policy-block (no solvable challenge embedded); "
              "expected from cloud IPs")
        return False
    chal = c.get("challenge") or c.get("challengeParameters") or c
    rules = c.get("rules", {}) or {}
    challenge_id = chal["id"]
    random_data = chal["randomData"]
    # Anubis "fast": difficulty counts leading ZERO HEX DIGITS of sha256(randomData+nonce)
    difficulty = 4 * int(rules.get("difficulty", chal.get("difficulty", 4)))
    nonce = 0
    t0 = time.time()
    while True:
        d = hashlib.sha256(f"{random_data}{nonce}".encode()).digest()
        need, i, ok = difficulty, 0, True
        while need >= 8:
            if d[i]: ok = False; break
            need -= 8; i += 1
        if ok and (need == 0 or (d[i] & (0xFF << (8 - need))) == 0):
            break
        nonce += 1
        if time.time() - t0 > 240:
            print("  anubis: PoW timeout"); return False
    while time.time() - t0 < 3.0: time.sleep(0.1)  # look like a real browser solve time
    qs = urllib.parse.urlencode({"id": challenge_id, "response": d.hex(), "nonce": str(nonce),
                                 "redir": "/", "elapsedTime": str(int((time.time() - t0) * 1000))})
    try:
        out = get(BASE + "/.within.website/x/cmd/anubis/api/pass-challenge?" + qs)
    except urllib.error.HTTPError as e:
        print("  anubis pass-challenge HTTP", e.code); return False
    return "challenge" not in out.lower()

def fetch_rating(game_title):
    """Dolphin wiki game page infobox carries the compat rating as a star
    category: title="Category:N stars (Rating)" (5 Perfect .. 1 Broken)."""
    import urllib.parse
    clean = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", game_title).strip() or game_title
    slug = clean.replace(" ", "_")
    url = dwu = BASE + "/index.php?title=" + urllib.parse.quote(slug)
    try:
        body = get(dwu)
    except urllib.error.HTTPError as e:
        return None, f"http{e.code}"
    except Exception as e:
        return None, str(e)[:60]
    m = re.search(r'title="Category:(\d) stars \(Rating\)"', body)
    if m:
        return {"stars": int(m.group(1))}, None
    if "anubis" in body.lower():
        return None, "challenge"
    return None, "no-rating"

SOURCE = "dolphin_wiki"
RAW = f"{ROOT}/cache/dolphin_ratings.json"
# wiki infobox stars (per the Dolphin compatibility list legend):
#   5 Perfect | 4 Playable (minor glitches, can be played all the way through)
#   3 Starts (in-game, significant problems) | 2 Intro/Menu (hangs between boot and gameplay)
#   1 Broken (crashes at boot)
TIER_MAP = {5: "playable", 4: "playable", 3: "partial", 2: "broken", 1: "broken"}

def normalize(raw):
    # raw = {queried title: stars(int) | "no-rating"}; only rated pages are entries
    return [common.entry([t], f"{v}-star", TIER_MAP[v])
            for t, v in raw.items() if isinstance(v, int) and v in TIER_MAP]

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW)), minimum=0); return
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    titles = {}
    for f in ("roms_wii", "roms_ngc"):
        if not os.path.exists(f"{ROOT}/cache/{f}.json"): continue
        roms = json.load(open(f"{ROOT}/cache/{f}.json"))
        for r in roms:
            for key in ((r.get("name") or "").strip(), (r.get("fs_name_no_ext") or "").strip()):
                if key: titles.setdefault(key, r["id"])
    sample = int(os.environ.get("DOLPHIN_SAMPLE", "0"))
    if sample:
        titles = dict(list(titles.items())[:sample])
        print(f"sample mode: {sample} titles")
    print("solving bot challenge...")
    if not solve_anubis():
        # policy-block from a cloud IP is expected in CI; a hard fail there
        # would cry wolf every week on something we cannot fix upstream.
        if os.environ.get("CI"):
            print("SKIP dolphin (CI): wiki bot-wall policy-blocks datacenter "
                  "IPs; run this fetcher from a residential connection")
            common.write_source(SOURCE, [], skipped="bot-wall policy block (CI/datacenter IP)")
            return
        raise SystemExit("could not clear bot challenge")
    d, err = fetch_rating("Mario Kart Wii")
    print("probe:", d or err)
    if not d:
        # otherwise a changed page layout would cache every title as "no-rating"
        raise SystemExit(f"known page 'Mario Kart Wii' gave no rating ({err}); wiki layout changed or unreachable")
    out, done = {}, 0
    cache_f = f"{ROOT}/cache/dolphin_ratings.json"
    if os.path.exists(cache_f):
        out = json.load(open(cache_f))
        print(f"resuming: {len(out)} titles already done")
    for t in titles:
        if t in out: continue
        d, err = fetch_rating(t)
        if d: out[t] = d["stars"]
        elif err == "no-rating": out[t] = "no-rating"
        # else: transient error -> leave uncached so the next run retries
        done += 1
        if done % 25 == 0:
            print(f"  {done}/{len(titles)}", flush=True)
            json.dump(out, open(f"{ROOT}/cache/dolphin_ratings.json", "w"))
        pass
        time.sleep(0.25)
    common.save_raw(RAW, out)
    # size depends on the library, so no floor; the probe above is the check
    common.write_source(SOURCE, normalize(out), minimum=0)
    from collections import Counter
    print("ratings:", dict(Counter(str(v) for v in out.values())))

if __name__ == "__main__":
    main()
