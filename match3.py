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
import os, re, sys, time, difflib, unicodedata
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))

ACCESSORY_RE = re.compile(
    r"\b(action replay|gameshark|game shark|codebreaker|code breaker|xploder|wild card|max drive"
    r"|cheat|memory card|drive thru|dvd player|network adapter|eyetoy|singstar (?:mic|kit)"
    r"|boot disk|infi?nite (loop|duty)|free mc ?boot|fmc ?boot|gs (?:v3|v4)|ultra boot"
    r"|power.?flash|power.?saves|swap magic|magikey|code junkie)\b", re.I)

# not games: demo/sampler/magazine discs, kiosk builds. Matched on normalized
# titles (lowercase, punctuation -> space), plus "(Demo)"/"(Kiosk)" file tags.
NONGAME_RE = re.compile(
    r"\b(demo dis[ck]s?|demo disk|playstation magazine|xbox magazine|playstation underground"
    r"|gaming monthly|jampack|multi game demo|experience disc|tech demo|kiosk|trade demo|game disc \d+)\b")
NONGAME_TAG_RE = re.compile(r"\((?:demo|kiosk|trade demo|tech demo)[^)]*\)", re.I)

# leading brand tokens RomM/IGDB often add and compat lists omit (normalized form)
BRAND_PREFIXES = ("disney pixar", "disney", "pixar", "dreamworks", "nickelodeon",
                  "tom clancy s", "cartoon network")

def is_nongame(name, fname):
    return bool(NONGAME_RE.search(norm_title(name)) or
                NONGAME_RE.search(norm_title(fname, from_file=True)) or
                NONGAME_TAG_RE.search(fname or ""))

def strip_brand(n):
    for b in BRAND_PREFIXES:
        if n.startswith(b + " ") and n[len(b) + 1:].strip():
            return n[len(b) + 1:]
    return None

def token_key(n):
    return " ".join(sorted(n.split()))

def is_shortened(alt, primary):
    """alt is a leading-token prefix of the primary name and drops a non-numeric
    tail (e.g. 'Prince of Persia' for 'Prince of Persia: Epilogue'): risky."""
    a, p = alt.split(), primary.split()
    return len(a) < len(p) and p[:len(a)] == a and not re.search(r"\d", a[-1] if a else "")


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

def norm_title(t, from_file=False, years=True):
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
    return expand_bare_years(t) if years else t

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

# numerals norm_title leaves as letters, plus spelled-out numbers
NUMBER_WORDS = {"v": 5, "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15, "xvi": 16,
                "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

def title_numbers(title):
    """Sequel numbers and years in a raw title or file name, tags and versions ignored."""
    t = re.sub(r"\bv\d+\.\d+\b", " ", re.sub(r"\([^)]*\)", " ", (title or "").replace("_", " ")), flags=re.I)
    t = re.sub(r"\bIIX\b", "II X", t)
    out = []
    for tok in norm_title(t, years=False).split():
        if tok in NUMBER_WORDS: out.append(str(NUMBER_WORDS[tok]))
        else: out += re.findall(r"\d+", tok)
    return out

def number_conflict(a, b, both=False):
    """True when two title_numbers() lists name different entries of a series:
    3 vs 5, or 2 vs nothing. "1" vs nothing is the same game, and a year on one
    side only is left to conflict_years(). both=True needs a differing number on
    each side, for names where one may just carry more words ("... 50 Wacky Jobs")."""
    if "".join(a) == "".join(b): return False   # "20-02" / "2002", "1/149" / "1149"
    a, b = [int(n) for n in a], [int(n) for n in b]
    is_year = lambda n: 1970 <= n <= 2039
    def left(x, y):
        short = {n % 100 for n in y if is_year(n)}   # 08 == 2008
        long = {n % 100 for n in x if is_year(n)}
        return [n for n in x if n not in y and n != 1 and not is_year(n) and n not in short and n not in long]
    la, lb = left(a, b), left(b, a)
    return bool(la and lb) if both else bool(la or lb)

def usable_id(i):
    """False for 8-hex Xbox title ids without a publisher code (two ASCII characters):
    FFED2000 is on every add-on content disc, 00000000 on homebrew."""
    if not re.fullmatch(r"[0-9A-F]{8}", i): return True
    return all(chr(int(i[n:n + 2], 16)).isalnum() and int(i[n:n + 2], 16) < 128 for n in (0, 2))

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
        if platform not in e.get("platforms", [platform]):
            continue   # page is about the other system's version
        e = dict(e)
        e["title"] = e["titles"][0] if e["titles"] else ""
        for i in e["ids"]:
            if usable_id(i): by_serial.setdefault(i, e)
        for t in dict.fromkeys(e["titles"]):
            k = norm_title(t)
            if k: by_title[k].append(e)
    for k, lst in by_title.items():
        # a version tagged for this platform beats an untagged namesake
        own = [e for e in lst if e.get("platforms")]
        if own: by_title[k] = own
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
        elif prob["kind"] == "superseded":
            pass  # normal for an append-only ledger; kept in the report for audit

    src_keys = list(by_title.keys())
    tokenset_index = {}
    for k in src_keys:
        if len(k.split()) >= 2:
            tokenset_index.setdefault(token_key(k), k)
    src_numbers = {k: title_numbers(next((t for t in lst[0]["titles"] if norm_title(t) == k), k))
                   for k, lst in by_title.items()}
    results, unmatched, review, accessory, nongame = [], [], [], [], []

    def emit(r, probe, cand, how):
        results.append({"rom_id": r["id"], "title": r.get("name") or r.get("fs_name_no_ext") or "",
                        "tier": tier_of(cand), "src_status": cand.get("status"),
                        "src_title": cand.get("title"), "how": how})

    for r in roms:
        fname = r.get("fs_name_no_ext") or r.get("fs_name") or ""
        name = r.get("name") or ""
        if ACCESSORY_RE.search(name) or ACCESSORY_RE.search(fname):
            accessory.append({"rom_id": r["id"], "title": name or fname}); continue
        if is_nongame(name, fname):
            nongame.append({"rom_id": r["id"], "title": name or fname}); continue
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
        name_numbers, file_numbers = title_numbers(name), title_numbers(fname)
        numbers = {norm_title(fname, from_file=True): file_numbers, norm_title(name): name_numbers}
        # pass 1: exact normalized title. File name first: RomM's name comes from a
        # metadata match that can pick another game of the series
        hit = next((p for p in [norm_title(fname)] + probes if p and p in by_title), None)
        if hit and hit != norm_title(fname) and hit == probes[0] and number_conflict(name_numbers, file_numbers, both=True):
            review.append({"rom_id": rid, "rom_title": fname, "near": by_title[hit][0].get("title"),
                           "score": "name-file-number"}); continue
        if hit:
            emit(r, hit, by_title[hit][0], "title-exact"); continue
        # pass 2: brand prefix dropped ("Disney Pixar Ratatouille" -> "Ratatouille")
        hit = next((sb for sb in (strip_brand(p) for p in probes) if sb and sb in by_title), None)
        if hit:
            emit(r, hit, by_title[hit][0], "title-brand"); continue
        # pass 3: same words, different order ("Dot Hack Part 1: Infection" ->
        # "Dot Hack - Infection Part 1"); identical token multisets, >=2 tokens
        hit = next((tokenset_index[token_key(p)] for p in probes
                    if len(p.split()) >= 2 and token_key(p) in tokenset_index), None)
        if hit:
            emit(r, hit, by_title[hit][0], "title-tokenset"); continue
        # pass 4: RomM alternative names (metadata providers), exact or token-set
        alt_hit = None
        for alt in (norm_title(a) for a in (r.get("alt_names") or [])):
            k = alt if alt in by_title else (tokenset_index.get(token_key(alt))
                                              if len(alt.split()) >= 2 else None)
            if k:
                alt_hit = (alt, k); break
        if alt_hit:
            alt, k = alt_hit
            if probes and is_shortened(alt, probes[0]):
                review.append({"rom_id": r["id"], "rom_title": name or fname,
                               "near": by_title[k][0].get("title"), "score": "alt-name-shortened"})
            else:
                emit(r, alt, by_title[k][0], "alt-name")
            continue
        # pass 5: in-order token subset (franchise prefix / suffix rules)
        done = False
        for probe in probes:
            auto_hit, review_hit = None, None
            for k in src_keys:
                ok, direction = subset_direction(probe, k)
                if not ok: continue
                if direction == "prefix-pad" and not conflict_years(probe, k):
                    auto_hit = auto_hit or by_title[k][0]
                elif direction == "suffix-pad" and review_hit is None and not conflict_years(probe, k):
                    # series-year style suffix => review only
                    if (re.search(r"\d", " ".join(k.split()[len(probe.split()):])) or YEAR_RE.search(k)
                            or number_conflict(numbers[probe], src_numbers[k])):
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

        # pass 6: fuzzy (character ratio) with year/sport/token-overlap guards
        best, bs, bestk, best_probe = None, 0.0, None, ""
        for probe in probes:
            for k in src_keys:
                if abs(len(k) - len(probe)) > max(8, len(probe) // 3): continue
                if conflict_years(probe, k) or number_conflict(numbers[probe], src_numbers[k]): continue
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
          f"unmatched={len(unmatched)} review={len(review)} accessory={len(accessory)} "
          f"nongame={len(nongame)}")
    print("tiers:", dict(tiers)); print("methods:", dict(ways))
    rep = {"platform": platform, "source": source_meta, "override_problems": ov_problems,
           "roms": len(roms), "matched": matched, "tiers": dict(tiers),
           "methods": dict(ways), "results": results, "accessory": accessory, "nongame": nongame,
           "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "unmatched_full": unmatched, "review_full": review,
           "unmatched_sample": unmatched[:80], "review": review[:80]}
    os.makedirs(f"{ROOT}/reports", exist_ok=True)
    out = f"{ROOT}/reports/{platform}_dryrun_v3.json"
    prev = None
    if os.path.exists(out):
        with open(out) as f:
            prev = json.load(f)
    changes = diff_reports(prev, rep)
    with open(f"{ROOT}/reports/{platform}_changes.json", "w") as f:
        json.dump(changes, f, indent=1)
    print(changes["summary"])
    tmp = out + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rep, f, indent=1)
    os.replace(tmp, out)
    print("report -> reports/%s_dryrun_v3.json" % platform)


TIER_RANK = {"playable": 0, "partial": 1, "broken": 2, "untested": 3}

def diff_reports(prev, cur):
    """What changed since the previous run of this platform (verdicts only)."""
    p = cur["platform"]
    if not prev:
        return {"platform": p, "since": None, "added": [], "removed": [], "promoted": [],
                "demoted": [], "summary": f"{p} changes: first run (no previous report)"}
    a = {r["rom_id"]: r for r in prev.get("results", [])}
    b = {r["rom_id"]: r for r in cur["results"]}
    pick = lambda r: {"rom_id": r["rom_id"], "title": r["title"], "tier": r["tier"],
                      "src_title": r.get("src_title"), "how": r.get("how")}
    added = [pick(b[k]) for k in b if k not in a]
    removed = [pick(a[k]) for k in a if k not in b]
    promoted, demoted = [], []
    for k in b.keys() & a.keys():
        ta, tb = a[k]["tier"], b[k]["tier"]
        if ta != tb:
            e = dict(pick(b[k]), was=ta)
            (promoted if TIER_RANK.get(tb, 9) < TIER_RANK.get(ta, 9) else demoted).append(e)
    summ = (f"{p} changes since {prev.get('generated_at') or 'previous run'}: "
            f"+{len(added)} newly matched, -{len(removed)} no longer matched, "
            f"{len(promoted)} promoted, {len(demoted)} demoted")
    return {"platform": p, "since": prev.get("generated_at"), "added": added, "removed": removed,
            "promoted": promoted, "demoted": demoted, "summary": summ}

if __name__ == "__main__":
    main()
