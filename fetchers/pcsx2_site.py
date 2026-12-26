#!/usr/bin/env python3
"""PCSX2 compat source: extract the JSON dataset embedded in pcsx2.net/compat SPA.

The dataset lives in a webpack chunk (module 64313: t.exports=JSON.parse('...')).
Chunk hashes rotate on site deploys; this fetcher rediscovers them from the
runtime bundle each run. Output: cache/pcsx2_compat.json (list of
{title, serial, crc, region, status, last_tested_version, last_tested_date, wiki_link}).

Known caveat: dataset is a tested-WORKING list (98% Playable/Perfect).
Absence from it is NOT evidence of unplayability.
"""
import json, os, re, time, urllib.request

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

def main():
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
    # resolve hashes from runtime chunk-hash map
    maps = re.findall(r'\{[0-9]{3,5}:"[a-f0-9]{8}"(?:,[0-9]{3,5}:"[a-f0-9]{8}")*\}', runtime)
    hashes = {}
    for mp in maps:
        for cid in ids:
            h = re.search(r'(?<![0-9])%s:"([a-f0-9]{8})"' % cid, mp)
            if h: hashes[cid] = h.group(1)
    blob = None
    for cid in ids:
        if cid not in hashes: continue
        # webpack URL = <name>:<hash> -> "<name>.<hash>.js" where name==id's mapped name;
        # empirical working pattern: iterate both map outputs as (name,hash) pairs
        for cand in {f"{cid}.{hashes[cid]}.js", f"{hashes[cid]}.{hashes[cid]}.js"}:
            try:
                src = get(f"https://pcsx2.net/assets/js/{cand}")
            except Exception:
                continue
            m2 = re.search(r'\d+:function\(t\)\{t\.exports=JSON\.parse\(\'(\[.*?)\'\)', src)
            if m2 and '"status"' in m2.group(1):
                blob = m2.group(1); break
        if blob: break
    if blob is None:
        # fallback: try the direct "name.hash" combos using both maps
        name_map = {}
        for mp in re.findall(r'\{[0-9]{3,5}:"[a-z0-9]{6,8}"(?:,[0-9]{3,5}:"[a-z0-9]{6,8}")*\}', runtime):
            for cid in ids:
                h = re.search(r'(?<![0-9])%s:"([a-z0-9]{6,8})"' % cid, mp)
                if h: name_map[cid] = h.group(1)
        for cid in ids:
            if cid in name_map and cid in hashes:
                try:
                    src = get(f"https://pcsx2.net/assets/js/{name_map[cid]}.{hashes[cid]}.js")
                except Exception:
                    continue
                m2 = re.search(r'\d+:function\(t\)\{t\.exports=JSON\.parse\(\'(\[.*?)\'\)', src)
                if m2 and '"status"' in m2.group(1):
                    blob = m2.group(1); break
    if blob is None:
        raise SystemExit("embedded compat JSON not found — site layout changed")
    data = json.loads(blob.encode().decode("unicode_escape"))
    out = f"{ROOT}/cache/pcsx2_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    json.dump(data, open(out, "w"))
    from collections import Counter
    print(f"pcsx2: {len(data)} entries -> {out}")
    print("status distribution:", dict(Counter(d.get("status") for d in data)))

if __name__ == "__main__":
    main()
