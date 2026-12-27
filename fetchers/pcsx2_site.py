#!/usr/bin/env python3
"""PCSX2 compat source: extract the JSON dataset embedded in pcsx2.net/compat SPA.

The dataset lives in a webpack chunk (module 64313: t.exports=JSON.parse('...')).
Chunk hashes rotate on site deploys; this fetcher rediscovers them from the
runtime bundle each run. Output: cache/pcsx2_compat.json (list of
{title, serial, crc, region, status, last_tested_version, last_tested_date, wiki_link}).

Known caveat: dataset is a tested-WORKING list (98% Playable/Perfect).
Absence from it is NOT evidence of unplayability.
"""
import json, os, re, time, urllib.request, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:132.0) Gecko/20100101 Firefox/132.0"}
# Direct: the gateway egress proxy only tunnels allowlisted hosts.
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def get(url, tries=4):
    req = urllib.request.Request(url, headers=UA)
    last = None
    for i in range(tries):
        try:
            with NOPROXY.open(req, timeout=30) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception as e:
            last = e
            time.sleep(2 + 2 * i)   # Cloudflare serves transient 404/429s; back off
    raise last

SOURCE = "pcsx2_site"
MIN_RATED = 1500  # about 60% of the Dec 2026 count; see common.write_source
RAW = f"{ROOT}/cache/pcsx2_compat.json"
# NOTE: tested-WORKING list; absence is not evidence of breakage.
TIER_MAP = {"Perfect": "playable", "Playable": "playable", "Ingame": "partial",
            "Menus": "partial", "Nothing": "broken", "Bootable": "broken", "Intro": "broken"}

def normalize(raw):
    return [common.entry([e.get("title")], e.get("status"), TIER_MAP.get(e.get("status"), "untested"),
                         ids=[e.get("serial")], region=e.get("region"))
            for e in raw if e.get("title")]

def unescape_js(blob):
    """Body of a JS single-quoted literal -> the JSON text it holds.

    Undo only the JS layer (\\' \\" and doubled backslashes: a quote inside a title is
    \\\\" here, \\" in the JSON). unicode_escape would turn UTF-8 into mojibake.
    """
    return re.sub(r"""\\(['"\\])""", r"\1", blob)

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW)), minimum=MIN_RATED); return
    html = get("https://pcsx2.net/compat/")
    rt = re.search(r'src=(/assets/js/runtime~main\.[a-f0-9]+\.js)', html)
    if not rt:
        raise SystemExit("runtime bundle not found — site layout changed")
    runtime = get("https://pcsx2.net" + rt.group(1))
    # chunk ids for the compat page: find the Promise.all([...]) entry for the page module
    main = re.search(r'src=(/assets/js/main\.[a-f0-9]+\.js)', html)
    mainsrc = get("https://pcsx2.net" + main.group(1))
    i = mainsrc.find('"@site/src/pages/compat/index.js"')
    if i < 0:
        raise SystemExit("compat page module not found — site layout changed")
    m = re.search(r'Promise\.all\(\[([^\]]+)\]\)', mainsrc[max(0, i - 400):i])
    if not m:
        raise SystemExit("compat page chunk list not found — site layout changed")
    ids = re.findall(r'n\.e\("(\d+)"\)', m.group(1))
    # runtime.js carries id->name and id->hash maps; which is which varies by build,
    # so collect every map value per chunk id and try URL combinations.
    maps = re.findall(r'\{[0-9]{3,8}:"[a-z0-9]{6,8}"(?:,[0-9]{3,8}:"[a-z0-9]{6,8}")*\}', runtime)
    vals = {}
    for mp in maps:
        for cid in ids:
            h = re.search(r'(?<![0-9])%s:"([a-z0-9]{6,8})"' % cid, mp)
            if h and h.group(1) not in vals.setdefault(cid, []):
                vals[cid].append(h.group(1))
    blob = None
    for cid in ids:
        vv = vals.get(cid, [])
        cands = []
        for a in vv:
            for b in vv:
                cands += [f"{a}.{b}.js"]
                if a != b: cands += [f"{b}.{a}.js"]
            cands += [f"{a}.js", f"{cid}.{a}.js", f"{a}.{cid}.js"]
        for cand in dict.fromkeys(cands):
            try:
                src = get(f"https://pcsx2.net/assets/js/{cand}", tries=2)
            except Exception:
                continue
            m2 = re.search(r'\d+:function\(t\)\{t\.exports=JSON\.parse\(\'(\[(?:[^\'\\]|\\.)*)\'\)', src)
            if m2 and '"status"' in m2.group(1) and '"title"' in m2.group(1):
                blob = m2.group(1)
                print(f"compat dataset in chunk {cand}")
                break
        if blob: break
    if blob is None:
        raise SystemExit("embedded compat JSON not found — site layout changed")
    data = json.loads(unescape_js(blob))
    out = f"{ROOT}/cache/pcsx2_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    common.save_raw(out, data)
    common.write_source(SOURCE, normalize(data), minimum=MIN_RATED)
    from collections import Counter
    print(f"pcsx2: {len(data)} entries -> {out}")
    print("status distribution:", dict(Counter(d.get("status") for d in data)))

if __name__ == "__main__":
    main()
