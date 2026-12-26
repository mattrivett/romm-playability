#!/usr/bin/env python3
"""Stage 2: match cached RomM roms vs cached compat source. DRY-RUN ONLY (no RomM writes).

SAFETY: reads only. Never writes to RomM. Writes local reports only.
"""
import json, os, re, sys, time, difflib, unicodedata
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))

def norm_title(t):
    if not t: return ""
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = re.sub(r"\([^)]*\)", " ", t)          # drop all parentheticals (region/rev noise)
    t = re.sub(r"\[[^\]]*\]", " ", t)
    t = re.sub(r"\b\w*(?:\d{4}|\d+k)\b", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t.lower())
    t = re.sub(r"\b(the|a|an)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()

CRC_RE = re.compile(r"\b([0-9A-Fa-f]{8})\b")
SERIAL_RE = re.compile(r"\b([A-Z]{4}[-]?\d{5})\b")

def main():
    platform = sys.argv[1] if len(sys.argv) > 1 else "ps2"
    roms = json.load(open(f"{ROOT}/cache/roms_{platform}.json"))

    if platform == "ps2":
        entries = json.load(open(f"{ROOT}/cache/pcsx2_compat.json"))
        tier_map = {"Perfect": "playable", "Playable": "playable", "Ingame": "partial",
                    "Menus": "partial", "Nothing": "broken", "Bootable": "broken", "Intro": "broken"}
        by_crc = defaultdict(list); by_title = defaultdict(list)
        for e in entries:
            if e.get("crc"): by_crc[e["crc"].upper()].append(e)
            by_title[norm_title(e["title"])].append(e)
        def tier_of(e): return tier_map.get(e.get("status"), "untested")
    else:
        raw = json.load(open(f"{ROOT}/cache/rpcs3_v1.json"))["results"]
        tier_map = {"Playable": "playable", "Ingame": "partial", "Intro": "broken",
                    "Nothing": "broken", "Not Testable": "broken"}
        by_serial = {}
        by_title = defaultdict(list)
        for s, e in raw.items():
            e2 = dict(e); e2["title"] = e.get("name", ""); e2["_serial"] = s
            by_serial[s.replace("-", "")] = e2
            by_title[norm_title(e.get("name", ""))].append(e2)
        def tier_of(e): return tier_map.get(e.get("status"), "untested")

    # index source titles by first-64 char buckets for cheap fuzzy candidate pruning
    results, unmatched, review = [], [], []
    src_keys = list(by_title.keys())
    fuzzy_cache = {}
    for r in roms:
        fname = " ".join(filter(None, [r.get("fs_name_no_ext") or r.get("fs_name") or "", " ".join(x or "" for x in r.get("files", []))]))
        title = r.get("name") or r.get("fs_name_no_tags") or r.get("fs_name") or ""
        match, how = None, None

        m = CRC_RE.search(fname)
        if platform == "ps2" and m and m.group(1).upper() in by_crc:
            cand = by_crc[m.group(1).upper()]
            match, how = cand[0], "crc"
        if platform != "ps2" and match is None:
            sm = SERIAL_RE.search(fname.upper())
            if sm and sm.group(1).replace("-", "") in by_serial:
                match, how = by_serial[sm.group(1).replace("-", "")], "serial"
        if match is None:
            nt = norm_title(title)
            if nt and nt in by_title:
                cand = by_title[nt]
                match, how = cand[0], "title-exact"
            else:
                key = (nt, platform)
                if key in fuzzy_cache:
                    bs, best = fuzzy_cache[key]
                else:
                    best, bs = None, 0.0
                    cands = [k for k in src_keys if abs(len(k) - len(nt)) <= max(8, len(nt) // 3) or (k and nt and k[:4] == nt[:4] and abs(len(k) - len(nt)) <= 14)]
                    for k in cands:
                        s = difflib.SequenceMatcher(None, nt, k).ratio()
                        if s > bs: bs, best = s, k
                    fuzzy_cache[key] = (bs, by_title[best][0] if best else None)
                    if best: best = by_title[best][0]
                if bs >= 0.92:
                    match, how = best, f"title-fuzzy:{bs:.2f}"
                elif bs >= 0.80 and best is not None:
                    review.append({"rom_id": r["id"], "rom_title": title, "near": best.get("title", best.get("name", "")), "score": round(bs, 2)})
                    continue
        if match is not None:
            results.append({"rom_id": r["id"], "title": title, "tier": tier_of(match),
                            "src_status": match.get("status"), "src_title": match.get("title") or match.get("name"), "how": how})
        else:
            unmatched.append({"rom_id": r["id"], "title": title})

    tiers = Counter(x["tier"] for x in results)
    ways = Counter(x["how"] for x in results)
    matched = len(results)
    print(f"{platform}: roms={len(roms)} matched={matched} ({100*matched/len(roms):.1f}%) unmatched={len(unmatched)} review={len(review)}")
    print("tiers:", dict(tiers))
    print("methods:", dict(ways))
    rep = {"platform": platform, "generated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
           "roms": len(roms), "matched": matched, "tiers": dict(tiers), "methods": dict(ways),
           "results": results, "unmatched_sample": unmatched[:60], "review": review[:60]}
    json.dump(rep, open(f"{ROOT}/reports/{platform}_dryrun.json", "w"), indent=1)
    print("report -> reports/%s_dryrun.json" % platform)

if __name__ == "__main__":
    main()
