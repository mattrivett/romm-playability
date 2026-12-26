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
    """Return (by_title, by_serial, tier_of). Raises if cache missing."""
    if platform == "ps2":
        entries = json.load(open(f"{ROOT}/cache/pcsx2_compat.json"))
        tier_map = {"Perfect": "playable", "Playable": "playable", "Ingame": "partial",
                    "Menus": "partial", "Nothing": "broken", "Bootable": "broken", "Intro": "broken"}
        by_title = defaultdict(list)
        for e in entries:
            by_title[norm_title(e["title"])].append(e)
        return by_title, {}, (lambda e: tier_map.get(e.get("status"), "untested"))
    if platform == "ps3":
        raw = json.load(open(f"{ROOT}/cache/rpcs3_v1.json"))["results"]
        tier_map = {"Playable": "playable", "Ingame": "partial", "Intro": "broken",
                    "Nothing": "broken", "Not Testable": "broken"}
        by_serial = {}
        by_title = defaultdict(list)
        for s, e in raw.items():
            titles = []
            for ps in (e.get("patchsets") or []):
                for pkg in (ps.get("packages") or []):
                    for t in (pkg.get("titles") or []):
                        if t.get("title"): titles.append(t["title"])
            main_t = titles[0] if titles else ""
            e2 = dict(e); e2["title"] = main_t; e2["_serial"] = s
            by_serial[s.replace("-", "")] = e2
            for tt in dict.fromkeys(titles):
                by_title[norm_title(tt)].append(e2)
        return by_title, by_serial, (lambda e: tier_map.get(e.get("status"), "untested"))
    if platform == "xbox360":
        entries = json.load(open(f"{ROOT}/cache/xenia_canary.json"))
        # Playable = fully playable; Gameplay = playable w/ issues; Loads = menu only
        tier_map = {"Playable": "playable", "Gameplay": "partial", "Loads": "broken",
                    "Unplayable": "broken", "Unknown": "untested"}
        by_serial, by_title = {}, defaultdict(list)
        for e in entries:
            eid = (e.get("id") or "").upper()
            if eid: by_serial.setdefault(eid, e)
            if e.get("title"): by_title[norm_title(e["title"])].append(e)
        return by_title, by_serial, (lambda e: tier_map.get(e.get("state"), "untested"))
    if platform == "switch":
        entries = json.load(open(f"{ROOT}/cache/yuzu_compat.json"))
        # yuzu CompatibilityStates: 0 Perfect,1 Great,2 Okay,3 Bad,4 Unplayable,5 Crashes,99 Not tested
        tier_map = {0: "playable", 1: "playable", 2: "partial", 3: "partial",
                    4: "broken", 5: "broken", 99: "untested"}
        by_serial, by_title = {}, defaultdict(list)
        for e in entries:
            for rel in (e.get("releases") or []):
                tid = (rel.get("id") or "").upper()
                if tid: by_serial.setdefault(tid, e)
            if e.get("title"): by_title[norm_title(e["title"])].append(e)
        return by_title, by_serial, (lambda e: tier_map.get(e.get("compatibility"), "untested"))
    if platform == "psvita":
        entries = json.load(open(f"{ROOT}/cache/vita3k_compat.json"))
        # Vita3K issue state labels
        tier_map = {"Playable": "playable", "Ingame +": "partial", "Ingame -": "partial",
                    "Intro": "broken", "Bootable": "broken"}
        by_serial, by_title = {}, defaultdict(list)
        for e in entries:
            if e.get("title_id"): by_serial.setdefault(e["title_id"].upper(), e)
            if e.get("title"): by_title[norm_title(e["title"])].append(e)
        return by_title, by_serial, (lambda e: tier_map.get(e.get("status"), "untested"))
    if platform == "xbox":
        entries = json.load(open(f"{ROOT}/cache/xemu_compat.json"))
        tier_map = {"Perfect": "playable", "Playable": "playable", "Starts": "partial",
                    "Intro": "broken", "Broken": "broken"}
        by_title = defaultdict(list)
        for e in entries:
            if e.get("name"):
                e = dict(e); e["title"] = e["name"]
                by_title[norm_title(e["name"])].append(e)
        return by_title, {}, (lambda e: tier_map.get(e.get("status"), "untested"))
    if platform in ("wii", "ngc"):
        rf = f"{ROOT}/cache/dolphin_ratings.json"
        # absent cache (e.g. CI skips the Dolphin fetch) => no source data, not a crash
        ratings = json.load(open(rf)) if os.path.exists(rf) else {}
        # dolphin wiki infobox stars: 5 Perfect, 4 Great, 3 Okay, 2 Bad, 1 Unplayable
        tier_map = {5: "playable", 4: "playable", 3: "partial", 2: "partial", 1: "broken"}
        by_title = defaultdict(list)
        for t, stars in ratings.items():
            if stars in tier_map:
                by_title[norm_title(t)].append({"title": t, "status": f"{stars}-star"})
        return by_title, {}, (lambda e: tier_map.get(int(e.get("status", "0").split("-")[0]), "untested"))
    if platform == "dreamcast":
        entries = json.load(open(f"{ROOT}/cache/redream_compat.json"))
        tier_map = {"Playable": "playable", "Starts": "partial", "Menus": "partial",
                    "Broken": "broken"}
        by_title = defaultdict(list)
        for e in entries:
            by_title[norm_title(e["title"])].append(e)
        return by_title, {}, (lambda e: tier_map.get(e.get("status"), "untested"))
    raise SystemExit(f"no source loader for platform: {platform}")


def main():
    platform = sys.argv[1] if len(sys.argv) > 1 else "ps2"
    roms = json.load(open(f"{ROOT}/cache/roms_{platform}.json"))
    by_title, by_serial, tier_of = load_source(platform)
    for lst in by_title.values():
        # best tier first: a game may appear under several source titles/regions
        order = {"playable": 0, "partial": 1, "broken": 2, "untested": 3}
        lst.sort(key=lambda e: order.get(tier_of(e), 4))

    src_keys = list(by_title.keys())
    # human overrides: overrides/<platform>_review.tsv  cols: action<TAB>rom_id<TAB>src_title
    forced, blocked = {}, set()
    ovf = f"{ROOT}/overrides/{platform}_review.tsv"
    if os.path.exists(ovf):
        for line in open(ovf):
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 2 or parts[0].startswith("#"): continue
            action, rid = parts[0], int(parts[1])
            if action == "block": blocked.add(rid)
            elif action == "force" and len(parts) >= 3:
                forced[rid] = parts[2].replace("\\n", "\n")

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
    rep = {"platform": platform, "roms": len(roms), "matched": matched, "tiers": dict(tiers),
           "methods": dict(ways), "results": results, "accessory": accessory,
           "unmatched_full": unmatched, "review_full": review,
           "unmatched_sample": unmatched[:80], "review": review[:80]}
    os.makedirs(f"{ROOT}/reports", exist_ok=True)
    json.dump(rep, open(f"{ROOT}/reports/{platform}_dryrun_v3.json", "w"), indent=1)
    print("report -> reports/%s_dryrun_v3.json" % platform)

if __name__ == "__main__":
    main()
