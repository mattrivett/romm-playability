#!/usr/bin/env python3
"""match2.py — improved offline matcher v2 (evaluated against cached data).

Improvements over match.py:
  - '&' -> 'and', roman numerals -> digits (Blade II == Blade 2)
  - 2-digit year expansion ('09 -> 2009), YEAR GUARD: conflicting explicit
    years disqualify an otherwise-good match (Backyard Baseball '10 != 2009)
  - token-subset containment path: "007 Agent Under Fire" matches
    "James Bond 007 - Agent Under Fire" (ordered tokens, no year conflict)
  - .hack / dot hack / ! prefix aliasing
  - tries BOTH RomM name and (cleaned) filename for each rom
Still dry-run only: no RomM writes.
"""
import json, os, re, sys, difflib, unicodedata
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))

ROMAN = {r'\bii\b': '2', r'\biii\b': '3', r'\biv\b': '4', r'\bix\b': '9',
         r'\bvol ii\b': 'vol 2', r' ii\b': ' 2', r'\bII\b': '2'}

def expand_years(t):
    # '09 / ’09 -> 2009 (70-99 -> 19xx else 20xx)
    def f(m):
        y = int(m.group(1))
        return str(1900 + y if y >= 70 else 2000 + y)
    return re.sub(r"[’'](\d{2})\b", f, t)

def norm_title(t, from_file=False):
    if not t: return ""
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    if from_file:
        t = re.sub(r"\((?:usa|europe|japan|world|korea|france|germany|spain|italy|brazil|netherlands|scen|1|2|3|4|5|rev[^)]*)\)", " ", t, flags=re.I)
        t = re.sub(r"\[[^\]]*\]", " ", t)
    else:
        t = re.sub(r"\([^)]*\)", " ", t)
        t = re.sub(r"\[[^\]]*\]", " ", t)
    t = expand_years(t)
    t = t.replace("&", " and ").replace("’", " ").replace("‘", " ")
    t = re.sub(r"\bvs\.?\b", " vs ", t, flags=re.I)
    for pat, rep in ROMAN.items():
        t = re.sub(pat, rep, t, flags=re.I)
    # .hack family aliasing
    t = re.sub(r"^[!.]\s*hack", "hack", t)
    t = re.sub(r"\bdot hack\b", "hack", t, flags=re.I)
    t = re.sub(r"[^a-z0-9 ]+", " ", t.lower())
    t = re.sub(r"\b(the|a|an)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()

YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")

def conflict_years(a, b):
    ya = {m.group(0) for m in YEAR_RE.finditer(a)}
    yb = {m.group(0) for m in YEAR_RE.finditer(b)}
    return bool(ya and yb and not (ya & yb))

def tokens(t): return t.split()

def subset_match(short, long):
    """All tokens of `short` appear in `long` in order, and short is not trivially tiny."""
    st, lt = tokens(short), tokens(long)
    if len(st) < 2: return False
    if len(st) > len(lt): st, lt = lt, st
    if len(st) / len(lt) < 0.4: return False
    i = 0
    for tok in lt:
        if i < len(st) and tok == st[i]: i += 1
    return i == len(st)

def main():
    platform = sys.argv[1] if len(sys.argv) > 1 else "ps2"
    roms = json.load(open(f"{ROOT}/cache/roms_{platform}.json"))

    if platform == "ps2":
        entries = json.load(open(f"{ROOT}/cache/pcsx2_compat.json"))
        tier_map = {"Perfect": "playable", "Playable": "playable", "Ingame": "partial",
                    "Menus": "partial", "Nothing": "broken", "Bootable": "broken", "Intro": "broken"}
        by_title = defaultdict(list)
        for e in entries:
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

    src_keys = list(by_title.keys())
    results, unmatched, review = [], [], []
    for r in roms:
        fname = r.get("fs_name_no_ext") or r.get("fs_name") or ""
        name = r.get("name") or ""
        cands_keys = []
        if platform != "ps2":
            sm = re.search(r"\b([A-Z]{4}[-]?\d{5})\b", fname.upper())
            if sm and sm.group(1).replace("-", "") in by_serial:
                e = by_serial[sm.group(1).replace("-", "")]
                results.append({"rom_id": r["id"], "title": name or fname, "tier": tier_of(e),
                                "src_status": e.get("status"), "src_title": e.get("title"), "how": "serial"})
                continue
        # try both sources of title truth
        for probe in (norm_title(name), norm_title(fname, from_file=True)):
            if not probe: continue
            if probe in by_title:
                cand = by_title[probe][0]
                results.append({"rom_id": r["id"], "title": name or fname, "tier": tier_of(cand),
                                "src_status": cand.get("status"), "src_title": cand.get("title"),
                                "how": "title-exact"})
                break
            # subset containment
            hit = None
            for k in src_keys:
                if (subset_match(probe, k) or subset_match(k, probe)) and not conflict_years(probe, k):
                    hit = k; break
            if hit:
                cand = by_title[hit][0]
                results.append({"rom_id": r["id"], "title": name or fname, "tier": tier_of(cand),
                                "src_status": cand.get("status"), "src_title": cand.get("title"),
                                "how": "title-subset"})
                break
            cands_keys.append(probe)
        else:
            # fuzzy pass with year guard
            best, bs, bestk = None, 0.0, None
            for probe in cands_keys:
                for k in src_keys:
                    if abs(len(k) - len(probe)) > max(8, len(probe) // 3): continue
                    if conflict_years(probe, k): continue
                    s = difflib.SequenceMatcher(None, probe, k).ratio()
                    if s > bs: bs, best, bestk = s, by_title[k][0], k
            if bs >= 0.90:
                results.append({"rom_id": r["id"], "title": name or fname, "tier": tier_of(best),
                                "src_status": best.get("status"), "src_title": best.get("title"),
                                "how": f"title-fuzzy:{bs:.2f}"})
            elif bs >= 0.78:
                review.append({"rom_id": r["id"], "rom_title": name or fname,
                               "near": best.get("title"), "score": round(bs, 2)})
            else:
                unmatched.append({"rom_id": r["id"], "title": name or fname})

    tiers = Counter(x["tier"] for x in results)
    ways = Counter(x["how"] for x in results)
    matched = len(results)
    print(f"{platform}: roms={len(roms)} matched={matched} ({100*matched/len(roms):.1f}%) unmatched={len(unmatched)} review={len(review)}")
    print("tiers:", dict(tiers))
    print("methods:", dict(ways))
    rep = {"platform": platform, "roms": len(roms), "matched": matched, "tiers": dict(tiers), "methods": dict(ways),
           "results": results, "unmatched_sample": unmatched[:60], "review": review[:60]}
    json.dump(rep, open(f"{ROOT}/reports/{platform}_dryrun_v2.json", "w"), indent=1)
    print("report -> reports/%s_dryrun_v2.json" % platform)

if __name__ == "__main__":
    main()
