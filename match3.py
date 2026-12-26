#!/usr/bin/env python3
"""match3.py — matcher v3. Dry-run only; offline against cache/.

v2 -> v3 fixes (from manual audit of v2 report):
  - accessories/cheat discs excluded from matching entirely (Action Replay,
    GameShark, CodeBreaker, Xploder, Wild Card, Max Drive...) — they are not
    games and produced absurd matches (Action Replay Max => Splinter Cell).
  - subset matching split by direction:
      * probe tokens missing from a *leading* (prefix) position of source
        = metadata-shortening pattern (publisher/franchise prefix) -> auto
      * missing tokens in a *trailing* position (series year/number suffix)
        -> REVIEW, never auto ("Backyard Baseball" != "...2009")
  - bare 2-digit year tokens expanded (MLB 06 -> mlb 2006, NASCAR 07 -> 2007),
    making the year guard catch series-year false matches.
  - fuzzy floor 0.90 with year guard; review band 0.78-0.90.
"""
import json
import os, re, sys, difflib, unicodedata
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))

ACCESSORY_RE = re.compile(
    r"\b(action replay|gameshark|game shark|codebreaker|code breaker|xploder|wild card|max drive"
    r"|cheat|memory card|drive thru|dvd player|network adapter|eyetoy|singstar (?:mic|kit)"
    r"|boot disk|infi?nite (loop|duty)|free mc ?boot|fmc ?boot|gs (?:v3|v4)|ultra boot"
    r"|power.?flash|swap magic|magikey|code junkie)\b", re.I)

ROMAN = [(r"\bvol(?:ume)?\.? (i{1,3}v?|iv|v|vi{0,3}x?|ix|x)\b", lambda m: "vol " + _roman(m.group(1))),
         (r"\b(mcdonalds|mcdonald's)\b", "mcdonalds")]

def _roman(s):
    vals = {"i":1,"ii":2,"iii":3,"iv":4,"v":5,"vi":6,"vii":7,"viii":8,"ix":9,"x":10}
    return str(vals.get(s.lower().rstrip('.'), s))

def expand_years(t):
    # quoted years: '09 -> 2009
    t = re.sub(r"[’'](\d{2})\b", lambda m: str(1900+int(m.group(1)) if int(m.group(1))>=70 else 2000+int(m.group(1))), t)
    return t

BARE_YEAR = re.compile(r"(?<=[a-z] )(?<!\d)(\d{2})(?=[ ,]|$)")
def expand_bare_years(t):
    def f(m):
        y = int(m.group(1))
        if 0 <= y <= 30: return "20" + m.group(1)
        if 70 <= y <= 99: return "19" + m.group(1)
        return m.group(0)
    return BARE_YEAR.sub(f, t)

def norm_title(t, from_file=False):
    if not t: return ""
    # strip symbols BEFORE NFKD (which decomposes TM -> "TM" letters, defeating later strip)
    t = re.sub(r"[\u2122\u00ae\u00a9\u2120\u2103\u2116]", " ", t)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = re.sub(r"\b(tm|mr|r|c)\s*$", " ", t)  # leftovers from decomposed symbols
    if from_file:
        t = re.sub(r"\((?:usa|europe|japan|world|korea|france|germany|spain|italy|brazil|netherlands|rev[^)]*|1|2|3|4|5)\)", " ", t, flags=re.I)
        t = re.sub(r"\[[^\]]*\]", " ", t)
    else:
        t = re.sub(r"\([^)]*\)", " ", t)
        t = re.sub(r"\[[^\]]*\]", " ", t)
    t = expand_years(t)
    t = t.replace("&", " and ").replace("’", " ").replace("‘", " ").replace("–", " ")
    t = re.sub(r"[™®©]", " ", t)
    t = re.sub(r"\bvs\.?\b", "vs", t, flags=re.I)
    t = re.sub(r"^[!.]?\s*hack\b", "hack", t)
    t = re.sub(r"\bdot hack\b", "hack", t, flags=re.I)
    t = t.lower()
    # roman numerals standing alone
    t = re.sub(r"\b(x|ix|viii|vii|vi|iv|iii|ii)\b", lambda m: _roman(m.group(1)), t)
    t = re.sub(r"\b(the|a|an)\b", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = expand_bare_years(t)
    return t

SPORT_TOKENS = {"nfl","nhl","nba","mlb","mls","ncaa","fifa","ufc","wwe","twda"}
def sport_conflict(a, b):
    sa = {t for t in a.split() if t in SPORT_TOKENS}
    sb = {t for t in b.split() if t in SPORT_TOKENS}
    return bool(sa and sb and sa != sb)

YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
def conflict_years(a, b):
    ya = {m.group(0) for m in YEAR_RE.finditer(a)}
    yb = {m.group(0) for m in YEAR_RE.finditer(b)}
    return bool(ya and yb and not (ya & yb))

def subset_direction(probe, src):
    """Return (ok, direction) where probe tokens appear in-order inside src tokens.
    direction 'prefix-pad': extras only at START of src (franchise prefix dropped by metadata).
    direction 'suffix-pad': extras at END of src (series year/number) — risky.
    direction 'same': probe == src."""
    pt, st = probe.split(), src.split()
    if pt == st: return True, "same"
    if len(pt) < 2 or len(pt) > len(st): return False, None
    # in-order subsequence + find where the gaps are
    gaps = []
    i = 0
    for j, tok in enumerate(st):
        if i < len(pt) and tok == pt[i]:
            i += 1
        else:
            gaps.append(j)
    if i != len(pt): return False, None
    if not gaps: return True, "same"  # probe == src duplicate tokens? no
    # all gap tokens must be contiguous and at start or end of src
    if gaps == list(range(gaps[0], gaps[-1]+1)):
        if gaps[-1] < len(st) - len(pt) + 1 and gaps[0] == 0:
            return True, "prefix-pad"
        if gaps[0] >= len(pt):
            return True, "suffix-pad"
    # gaps anywhere but count as mixed
    return True, "mixed"

def load_source(platform):
    """Return (by_title, by_serial, tier_of, meta) from cache/source_<src>.json.

    Every adapter writes the same normalized shape (see fetchers/common.py), so
    there is no per-platform code here. Raises if the source file is missing.
    """
    import plat_config
    src = plat_config.source(platform)
    path = f"{ROOT}/cache/source_{src}.json"
    if not os.path.exists(path):
        raise SystemExit(f"{platform}: {path} missing - run fetchers/{src}.py "
                         f"(or fetchers/{src}.py --from-cache to rebuild from the raw cache)")
    with open(path) as f:
        doc = json.load(f)
    if doc.get("schema") != 1:
        raise SystemExit(f"{path}: unsupported schema {doc.get('schema')!r}; re-run the fetcher")
    if doc.get("skipped"):
        print(f"WARNING {platform}: source {src} was skipped at fetch time ({doc['skipped']}); "
              f"it has no verdicts")
    by_title, by_serial = defaultdict(list), {}
    for e in doc["entries"]:
        e = dict(e)
        e["title"] = e["titles"][0] if e["titles"] else ""
        for i in e["ids"]:
            by_serial.setdefault(i, e)
        for t in dict.fromkeys(e["titles"]):
            k = norm_title(t)
            if k: by_title[k].append(e)
    meta = {"source": src, "fetched_at": doc.get("fetched_at"), "skipped": doc.get("skipped"),
            "entries": len(doc["entries"])}
    return by_title, by_serial, (lambda e: e["tier"]), meta


def main():
    platform = sys.argv[1] if len(sys.argv) > 1 else "ps2"
    roms = json.load(open(f"{ROOT}/cache/roms_{platform}.json"))
    by_title, by_serial, tier_of, source_meta = load_source(platform)
    for lst in by_title.values():
        # best tier first: a game may appear under several source titles/regions
        order = {"playable": 0, "partial": 1, "broken": 2, "untested": 3}
        lst.sort(key=lambda e: order.get(tier_of(e), 4))

    src_keys = list(by_title.keys())
    # human verdict ledger (overrides.py): keyed on file name / hash, not rom_id
    import overrides
    forced, blocked, ov_problems = overrides.resolve(overrides.load(platform), roms)
    for prob in ov_problems:
        if prob["kind"] == "stale-key":
            print(f"STALE override (line {prob['line']}): {prob['action']} {prob['key']} - matches no rom")
        else:
            print(f"override conflict: rom {prob['rom_id']} is both forced and blocked ({prob['note']})")

    src_keys = list(by_title.keys())
    results, unmatched, review, accessory = [], [], [], []

    def emit(r, probe, cand, how):
        results.append({"rom_id": r["id"], "title": r.get("name") or r.get("fs_name_no_ext") or "",
                        "tier": tier_of(cand), "src_status": cand.get("status"),
                        "src_title": cand.get("title"), "how": how})

    for r in roms:
        fname = r.get("fs_name_no_ext") or r.get("fs_name") or ""
        name = r.get("name") or ""
        if ACCESSORY_RE.search(name) or ACCESSORY_RE.search(fname):
            accessory.append({"rom_id": r["id"], "title": name or fname}); continue
        rid = r["id"]
        if rid in blocked:
            unmatched.append({"rom_id": rid, "title": name or fname}); continue
        if rid in forced:
            key = norm_title(forced[rid])
            cand = (by_title.get(key) or [None])[0]
            if cand is not None:
                emit(r, None, cand, "override-ok"); continue
            ov_problems.append({"kind": "force-title-not-in-source", "rom_id": rid,
                                "src_title": forced[rid]})
            print(f"override: force for rom {rid} names {forced[rid]!r}, not in source; "
                  f"falling back to automatic matching")

        if by_serial:
            serial = (r.get("title_id") or "").replace("-", "").upper()
            if serial and serial in by_serial:
                emit(r, None, by_serial[serial], "serial-titleid"); continue
            # 8-hex xbox title id, or 16-hex switch title id in the filename tags
            any_serial = None
            for cand in (fname.upper(), name.upper()):
                for m16 in re.finditer(r"\b(0100[0-9A-F]{12})\b", cand):
                    if m16.group(1) in by_serial:
                        emit(r, None, by_serial[m16.group(1)], "serial-filename16"); any_serial = True; break
                if any_serial: break
                for m8 in re.finditer(r"\b([A-F0-9]{4}-?[0-9A-F]{4})\b", cand):
                    s8 = m8.group(1).replace("-", "")
                    if s8 in by_serial:
                        emit(r, None, by_serial[s8], "serial-filename8"); any_serial = True; break
                if any_serial: break
            if any_serial: continue
            sm = re.search(r"\b([A-Z]{4}[-]?\d{5})\b", fname.upper())
            if sm and sm.group(1).replace("-", "") in by_serial:
                emit(r, None, by_serial[sm.group(1).replace("-", "")], "serial"); continue

        probes = [p for p in (norm_title(name), norm_title(fname, from_file=True)) if p]
        done = False
        for probe in probes:
            if probe in by_title:
                emit(r, probe, by_title[probe][0], "title-exact"); done = True; break
            auto_hit, review_hit = None, None
            for k in src_keys:
                ok, direction = subset_direction(probe, k)
                if not ok: continue
                if direction == "prefix-pad" and not conflict_years(probe, k):
                    auto_hit = auto_hit or by_title[k][0]
                elif direction == "suffix-pad" and review_hit is None and not conflict_years(probe, k):
                    # series-year style suffix => review only
                    if re.search(r"\d", " ".join(k.split()[len(probe.split()):])) or YEAR_RE.search(k):
                        review_hit = (k, by_title[k][0]); continue
                    auto_hit = auto_hit or by_title[k][0]   # pure-word suffix ("the video game")
                elif direction == "mixed" and review_hit is None:
                    review_hit = (k, by_title[k][0])
            if auto_hit:
                emit(r, probe, auto_hit, "title-subset"); done = True; break
            if review_hit:
                review.append({"rom_id": r["id"], "rom_title": name or fname,
                               "near": review_hit[1].get("title"), "score": "subset-suffix"})
                done = True; break
        if done: continue

        best, bs, bestk, best_probe = None, 0.0, None, ""
        for probe in probes:
            for k in src_keys:
                if abs(len(k) - len(probe)) > max(8, len(probe) // 3): continue
                if conflict_years(probe, k): continue
                s = difflib.SequenceMatcher(None, probe, k).ratio()
                if s > bs: bs, best, bestk, best_probe = s, by_title[k][0], k, probe
        demoted = None
        if best and bs >= 0.90:
            ta, tb = best_probe.split(), bestk.split()
            ja = len(set(ta) & set(tb)) / max(1, len(set(ta) | set(tb))) if ta or tb else 0
            if sport_conflict(best_probe, bestk):
                bs = 0.0  # different sport codes (NHL vs NFL) are never typos
            elif 0.90 <= bs < 0.97 and ja < 0.55:
                # high char-ratio but low token overlap = shared franchise prefix
                # only ("Yu-Gi-Oh! GX Tag Force" vs "Yu-Gi-Oh! Beginning of Destiny")
                demoted = (best_probe, best, bestk)
                bs = 0.0
        if demoted:
            review.append({"rom_id": r["id"], "rom_title": name or fname,
                           "near": demoted[1].get("title"), "score": "low-token-overlap"})
        elif best and bs >= 0.90:
            # tier-asymmetric risk: weak-evidence matches may only land a game
            # in Playable; a partial/broken verdict requires strong evidence.
            how = f"title-fuzzy:{bs:.2f}"
            if tier_of(best) != "playable" and bs < 0.95:
                review.append({"rom_id": r["id"], "rom_title": name or fname,
                               "near": best.get("title"), "score": round(bs, 2)})
            else:
                emit(r, None, best, how)
        elif best and bs >= 0.78:
            review.append({"rom_id": r["id"], "rom_title": name or fname,
                           "near": best.get("title"), "score": round(bs, 2)})
        else:
            unmatched.append({"rom_id": r["id"], "title": name or fname})

    tiers = Counter(x["tier"] for x in results)
    ways = Counter(x["how"] for x in results)
    matched = len(results)
    print(f"{platform}: roms={len(roms)} matched={matched} ({100*matched/len(roms):.1f}%) "
          f"unmatched={len(unmatched)} review={len(review)} accessory={len(accessory)}")
    print("tiers:", dict(tiers)); print("methods:", dict(ways))
    rep = {"platform": platform, "source": source_meta, "override_problems": ov_problems,
           "roms": len(roms), "matched": matched, "tiers": dict(tiers),
           "methods": dict(ways), "results": results, "accessory": accessory,
           "unmatched_full": unmatched, "review_full": review,
           "unmatched_sample": unmatched[:80], "review": review[:80]}
    os.makedirs(f"{ROOT}/reports", exist_ok=True)
    json.dump(rep, open(f"{ROOT}/reports/{platform}_dryrun_v3.json", "w"), indent=1)
    print("report -> reports/%s_dryrun_v3.json" % platform)

if __name__ == "__main__":
    main()
