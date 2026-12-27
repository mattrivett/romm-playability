#!/usr/bin/env python3
"""Dolphin (Wii/GameCube) compat source: wiki.dolphin-emu.org game pages.

The wiki sits behind Anubis (proof-of-work). The challenge page embeds a JSON
block; we find a nonce so sha256(randomData+nonce) has <difficulty> leading
ZERO HEX DIGITS, then GET /.within.website/x/cmd/anubis/api/pass-challenge,
which sets the access cookie. Datacenter IPs are policy-blocked (no challenge).

Every rated page is in "Category:N stars (Rating)" (5 Perfect .. 1 Broken,
0 = not rated yet), so ~25 category pages give the whole list with exact titles.
Titles that carry a system tag ("Metroid Prime (GC)") only count for that platform.

RomM games the list does not match are then looked up by name, one request
each, because the wiki redirects some alternative titles ("Resident Evil 0").
The answers are cached, so later runs only look up new games. Output:
  cache/dolphin_list.json     {page title: stars}
  cache/dolphin_aliases.json  {looked-up title: page title | null (no such page)}
Transient failures are NOT cached, so the next run retries them.
"""
import hashlib, html, http.cookiejar, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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

def parse_category(body):
    """One category page -> (titles, url of the next page or None, stated total or None)."""
    m = re.search(r"out of ([\d,]+) total", body)
    total = int(m.group(1).replace(",", "")) if m else None
    start = body.find('id="mw-pages"')
    if start < 0:
        return [], None, total
    sec = body[start:].split('class="printfooter"')[0]
    titles = [html.unescape(t) for t in re.findall(r'<li><a href="[^"]+"[^>]*title="([^"]+)"', sec)]
    nxt = re.search(r'href="([^"]*pagefrom=[^"]*)"', sec)
    return titles, html.unescape(nxt.group(1)) if nxt else None, total

def fetch_list():
    """{page title: stars} for every page in the rating categories."""
    out = {}
    for stars in range(5, -1, -1):
        url, got, total, seen = "/index.php?title=" + urllib.parse.quote(f"Category:{stars}_stars_(Rating)"), set(), None, set()
        while url and url not in seen:
            seen.add(url)
            titles, url, t = parse_category(get(BASE + url))
            got.update(titles)
            total = t or total
            time.sleep(1)
        if total and len(got) < 0.95 * total:
            raise SystemExit(f"{stars}-star list incomplete: {len(got)} of {total}; wiki layout changed?")
        print(f"  {stars} stars: {len(got)}", flush=True)
        for t in got:
            out.setdefault(t, stars)
    return out

def wiki_style(title):
    """RomM/No-Intro name -> likely wiki title: tags off, "A - B" -> "A: B"."""
    t = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", title).strip() or title
    t = re.sub(r"^(.*?), (The|A|An)(?= - |$)", r"\2 \1", t)
    return t.replace(" - ", ": ", 1)

def resolve_page(title):
    """(page title after redirects | None if there is no such page, error | None)."""
    try:
        body = get(BASE + "/index.php?title=" + urllib.parse.quote(title.replace(" ", "_")))
    except urllib.error.HTTPError as e:
        return None, None if e.code == 404 else f"http{e.code}"
    except Exception as e:
        return None, str(e)[:60]
    m = re.search(r'"wgPageName":("(?:[^"\\]|\\.)*")', body)
    if not m:
        return None, "unexpected page"
    return json.loads(m.group(1)).replace("_", " "), None

SOURCE = "dolphin_wiki"
RAW = f"{ROOT}/cache/dolphin_list.json"
ALIASES = f"{ROOT}/cache/dolphin_aliases.json"
OLD_RATINGS = f"{ROOT}/cache/dolphin_ratings.json"   # per-title cache of the previous fetcher
# wiki infobox stars (per the Dolphin compatibility list legend):
#   5 Perfect | 4 Playable (minor glitches, can be played all the way through)
#   3 Starts (in-game, significant problems) | 2 Intro/Menu (hangs between boot and gameplay)
#   1 Broken (crashes at boot) | 0 not rated
TIER_MAP = {5: "playable", 4: "playable", 3: "partial", 2: "broken", 1: "broken", 0: "untested"}
# trailing "(tag)" on a page title -> RomM platform; None = Virtual Console / arcade, not a disc game
TAG_PLATFORM = {"Wii": "wii", "WiiWare": "wii", "Wii Mini": "wii", "Metroid Prime: Trilogy": "wii", "GC": "ngc",
                **dict.fromkeys(("Arcade", "Triforce", "NES", "SNES", "N64", "SMS", "Genesis", "TurboGrafx-16",
                                 "MSX", "C64", "Neo Geo", "Wii U"))}

def normalize(raw, aliases=None):
    names = {}
    for alias, page in (aliases or {}).items():
        if page: names.setdefault(page, []).append(alias)
    out = []
    for t, v in raw.items():
        if v not in TIER_MAP: continue
        tag = re.search(r"\(([^()]*)\)$", t)
        extra = {}
        if tag and tag.group(1) in TAG_PLATFORM:
            plat = TAG_PLATFORM[tag.group(1)]
            if plat is None: continue
            extra["platforms"] = [plat]
        out.append(common.entry([t] + names.get(t, []), f"{v}-star", TIER_MAP[v], **extra))
    return out

def load_json(path):
    if not os.path.exists(path): return {}
    with open(path) as f: return json.load(f)

def to_look_up(pages, aliases):
    """Names worth a page request: RomM games no list title matches, plus names
    the previous fetcher found a rating under (redirects)."""
    from match3 import ACCESSORY_RE, is_nongame, norm_title
    known = {norm_title(t) for t in pages}
    want = [t for t, v in load_json(OLD_RATINGS).items() if isinstance(v, int)]
    for f in ("roms_wii", "roms_ngc"):
        for r in load_json(f"{ROOT}/cache/{f}.json"):
            name, fname = (r.get("name") or "").strip(), (r.get("fs_name_no_ext") or "").strip()
            if ACCESSORY_RE.search(name) or ACCESSORY_RE.search(fname) or is_nongame(name, fname): continue
            if norm_title(name) in known or norm_title(fname, from_file=True) in known: continue
            want += [wiki_style(n) for n in (name, fname) if n]
    return [t for t in dict.fromkeys(want) if t not in aliases and norm_title(t) not in known]

# about 60% of the list's rated entries on 2026-12-27
MINIMUM = 1900

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW), load_json(ALIASES)), minimum=MINIMUM); return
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
    pages = fetch_list()
    aliases = load_json(ALIASES)
    todo, errors = to_look_up(pages, aliases), 0
    print(f"{len(pages)} pages listed; looking up {len(todo)} unmatched names")
    for n, t in enumerate(todo, 1):
        page, err = resolve_page(t)
        if err: errors += 1
        else: aliases[t] = page
        if n % 25 == 0:
            print(f"  {n}/{len(todo)}", flush=True)
            common.save_raw(ALIASES, aliases)
        time.sleep(0.5)
    if errors: print(f"  {errors} lookups failed; retried next run")
    common.save_raw(ALIASES, aliases)
    common.write_source(SOURCE, normalize(pages, aliases), minimum=MINIMUM)
    common.save_raw(RAW, pages)

if __name__ == "__main__":
    main()
