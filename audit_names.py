#!/usr/bin/env python3
"""audit_names.py - list roms whose RomM title looks like a different game than the file name.

Read-only: it never writes to RomM. Fix a title in RomM itself (Edit, or Manual match).

Usage: python3 audit_names.py [--fetch] [--all | platform ...]
  platform   a platform from config.yaml or any RomM platform folder or slug (psx, snes, ...);
             default: every platform that has a state/ file
  --all      every platform in RomM that has roms (a large library takes a while to download)
  --fetch    download the rom lists again first (do this after fixing titles)

Writes reports/csv/NAME_AUDIT.csv, or NAME_AUDIT_<platform>.csv when platforms are named
(utf-8-sig, Excel-safe), surest problems first:
  wrong    - broken text, another number in the series, or a title that belongs to another file
  language - the title is in French, Spanish, ... but the file name is not
  vague    - only the start of the file's title ("Just Dance" for "Just Dance - Greatest Hits")
  check    - the words differ: a wrong match, or the same game's name in another region
  demo     - magazine, demo and kiosk discs
  minor    - probably fine: special editions, a brand left out, Japanese titles of fan translations
Titles that RomM lists as an alternative name of the game are accepted.
"""
import csv, difflib, functools, glob, json, os, re, sys
from collections import Counter, defaultdict

import plat_config
from match3 import ACCESSORY_RE, is_nongame, norm_title, number_conflict, strip_brand, title_numbers, token_key

ROOT = os.path.dirname(os.path.abspath(__file__))
LEVELS = ("wrong", "language", "vague", "check", "demo", "minor")
# words that do not tell two games apart
FILLER = {"and", "of", "video", "game", "videogame", "edition", "official", "s"}
DIGITS = {"zero": "0", "two": "2", "three": "3", "four": "4"}
# an edition as the last part of a title: " - Game of the Year Edition", " Collector's Edition"
EDITION_RE = re.compile(r"( - (?:(?! - ).)*\b(edition|director's cut)\b.*| \S+ edition)$", re.I)
FOREIGN = {"le", "la", "les", "du", "des", "de", "et", "une", "ce", "dieu", "el", "los", "las", "del", "der", "und"}

def file_title(fname):
    """File name without tags, dump versions and underscores."""
    t = re.sub(r"(\.(tap|tzx|z80|sna|szx|mgt|trd|scl|dsk|d64|t64|crt|adf|ipf|rom|bin|cue|iso))+$", "", fname, flags=re.I)
    joined = t != fname or re.search(r"_v\d", fname)      # tape and disk sets write JoinedUpNames
    t = re.sub(r"\s*(\([^)]*\)|\[[^\]]*\])", " ", t.replace("_", " ")).strip()
    if joined and " " not in t:                                  # KnightTyme128 -> Knight Tyme 128
        t = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[A-Z0-9])(?=[A-Z][a-z])", " ", t)
        t = re.sub(r"^(.+) (The|A|An)$", r"\2 \1", t)
        t = re.sub(r" (V ?\d|48|128)$", "", t)          # versions of one game
    t = re.sub(r"\bv\d+\.\d+\b.*$", "", t)
    return re.sub(r"\s+", " ", t).strip() or fname

def display_title(fname):
    """File title in RomM's style: 'Sims 2, The - Pets' -> 'The Sims 2: Pets'."""
    t = re.sub(r"^(.*?), (The|A|An)(?= - |$)", r"\2 \1", file_title(fname))
    return t.replace(" - ", ": ", 1)

@functools.lru_cache(maxsize=None)
def forms(title):
    """Comparable spellings of a title."""
    n = " ".join(DIGITS.get(w, w) for w in norm_title(title).split())
    out = {n, strip_brand(n) or n}
    out |= {" ".join(w for w in x.split() if w not in FILLER) for x in list(out)}
    return {x for x in out if x}

def same(a, b):
    fa, fb = forms(a), forms(b)
    flat = lambda s: {x.replace(" ", "") for x in s} | {token_key(x).replace(" ", "") for x in s}
    return bool(flat(fa) & flat(fb))

def starts_with(long, short):
    return any(x.startswith(y + " ") for x in forms(long) for y in forms(short))

def words_only_in(a, b):
    """Words of a that b lacks, for the closest spellings."""
    return min((set(x.split()) - set(y.split()) for x in forms(a) for y in forms(b)), key=len)

def similarity(a, b):
    """0..1; the better of shared words and character ratio, over all spellings."""
    best = 0.0
    for x in forms(a):
        for y in forms(b):
            tx, ty = set(x.split()), set(y.split())
            best = max(best, len(tx & ty) / len(tx | ty), difflib.SequenceMatcher(None, x, y).ratio())
    return best

def title_of(r):
    return file_title(r["fs_name_no_ext"] or r["fs_name"])

def title_owners(platform, roms):
    """{normalized RomM title: [(platform, rom)]} for files whose own name is that title."""
    out = defaultdict(list)
    for r in roms:
        if same(title_of(r), r["name"] or ""):
            out[norm_title(r["name"])].append((platform, r))
    return out

def judge(platform, r, owners):
    """(level, reason) for one rom, or None when the title fits the file."""
    fname, name = r["fs_name_no_ext"] or r["fs_name"], (r["name"] or "").strip()
    name = re.sub(r"^~[^~]+~\s*", "", name)          # "~Prototype~ Galleon"
    mine = title_of(r)
    if not name or ACCESSORY_RE.search(fname) or re.search(r"\bfor use with\b", fname, re.I): return None
    if "\\" in name: return "wrong", "broken text in title"
    if any(same(mine, t) for t in [name, *name.split(" | "), *(r.get("alt_names") or [])]): return None
    if is_nongame(name, fname) or is_nongame(mine, fname): return "demo", "magazine, demo or kiosk disc"

    if not forms(name) or not forms(mine):            # nothing left after folding to ASCII
        return ("language", "title in another script") if forms(mine) else None
    alike = similarity(mine, name)
    extra, missing = words_only_in(name, mine), words_only_in(mine, name)
    numbers = title_numbers(mine), title_numbers(name)
    translated = "[T-En" in fname
    # a release from Asia often carries the game's western title in RomM
    asian = re.search(r"\((Japan|Asia|Korea|China|Taiwan|Hong Kong)", fname) and not re.search(r"USA|Europe|World", fname)
    if number_conflict(*numbers, both=True) and alike >= 0.5:
        return "wrong", "different number in the series"
    if same(EDITION_RE.sub("", mine), name) and not number_conflict(*numbers):
        return "minor", "edition not in the title"
    owner = next((o for o in owners.get(norm_title(name), []) if not same(title_of(o[1]), mine)), None)
    nested = starts_with(mine, name) or starts_with(name, mine)
    # on another platform, a shorter or longer title is just the same series
    if owner and not (nested and owner[0] != platform):
        where = "" if owner[0] == platform else f" ({owner[0]})"
        return ("check" if translated or asian else "wrong"), f"title belongs to {owner[1]['fs_name']}{where}"
    if re.search(r"\bhack\b", fname, re.I) and starts_with(mine, name): return "minor", "hack with the original game's title"
    if translated: return "minor", "fan translation, RomM has another title"
    if extra & FOREIGN: return "language", "title in another language"
    if starts_with(mine, name): return "vague", "subtitle missing"
    if number_conflict(*numbers): return "check", "number in only one of the titles"
    if starts_with(name, mine):
        first = min((x[len(y):].split() for x in forms(name) for y in forms(mine) if x.startswith(y + " ")), key=len)[0]
        return ("check", "number added to the title") if first.isdigit() else None   # else the longer official title
    if not extra or not missing: return "minor", "a few words left out or added"
    return ("check", f"words differ ({alike:.0%} alike)") if alike < 0.85 else None

def audit(rom_lists):
    """[(level, platform, reason, rom)] for {platform: roms}, surest problems first."""
    owners = defaultdict(list)
    for p, roms in rom_lists.items():
        for title, files in title_owners(p, roms).items(): owners[title] += files
    out = []
    for p, roms in rom_lists.items():
        # an owner on the same platform is the better evidence
        for r in roms:
            key = norm_title(re.sub(r"^~[^~]+~\s*", "", r["name"] or ""))
            mine = {key: sorted(owners.get(key, []), key=lambda o: o[0] != p)}
            found = judge(p, r, mine)
            if found: out.append((found[0], p, found[1], r))
    return sorted(out, key=lambda x: (LEVELS.index(x[0]), x[1], x[3]["fs_name"].lower()))

def has_titles(roms):
    """False when most files carry short set names (sf2ce.zip) instead of titles."""
    names = [r["fs_name_no_ext"] or r["fs_name"] for r in roms]
    return sum(bool(re.fullmatch(r"[a-z0-9_]{1,12}", n)) for n in names) <= len(names) / 2

@functools.lru_cache(maxsize=None)
def romm_platforms():
    """{name used here: RomM platform id} for every platform with roms. The name is the
    one from config.yaml if there is one, else RomM's folder name (slugs can repeat)."""
    import fetch_romm
    known = {pid: name for name, pid in plat_config.platform_ids().items()}
    return {known.get(p["id"], p["fs_slug"]): p["id"]
            for p in fetch_romm.romm_get("/api/platforms") if p.get("rom_count")}

def load(platform, fetch):
    path = f"{ROOT}/cache/roms_{platform}.json"
    if fetch or not os.path.exists(path):
        import fetch_romm
        if not fetch_romm.TOKEN: raise SystemExit("ROMM_API_TOKEN is not set")
        pid = plat_config.platform_ids().get(platform)
        if pid is None:
            pid = romm_platforms().get(platform)
        if pid is None:
            ids = [p["id"] for p in fetch_romm.romm_get("/api/platforms") if p["slug"] == platform and p.get("rom_count")]
            if len(ids) != 1:
                raise SystemExit(f"'{platform}' names {len(ids)} RomM platforms; known names: {' '.join(sorted(romm_platforms()))}")
            pid = ids[0]
        print(f"{platform}: fetching", flush=True)
        fetch_romm.fetch(platform, pid)
    with open(path) as f:
        return json.load(f)

def managed():
    """Platforms this tool manages: those with a state/ file."""
    return sorted(os.path.basename(p)[:-5] for p in glob.glob(f"{ROOT}/state/*.json"))

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    unknown = [a for a in sys.argv[1:] if a.startswith("--") and a not in ("--fetch", "--all")]
    if unknown: raise SystemExit(f"unknown option {unknown[0]}\n\n{__doc__}")
    if "--all" in sys.argv: args = []
    platforms = sorted(romm_platforms()) if "--all" in sys.argv else args or managed()
    if not platforms: raise SystemExit("no state/*.json; name the platforms to audit")
    base = (plat_config.base_url() or "").rstrip("/")
    if not base or "example.com" in base:
        base = ""; print("ROMM_BASE_URL is not set: the report will have no links")
    lists = {}
    for p in platforms:
        roms = load(p, "--fetch" in sys.argv)
        if has_titles(roms): lists[p] = roms
        else: print(f"{p}: skipped, its file names are set names, not titles")
    rows = audit(lists)
    for p, roms in lists.items():
        n = Counter(level for level, plat, _, _ in rows if plat == p)
        print(f"{p}: {len(roms)} roms, " + " ".join(f"{level}={n[level]}" for level in LEVELS))
    os.makedirs(f"{ROOT}/reports/csv", exist_ok=True)
    out = f"{ROOT}/reports/csv/" + "_".join(["NAME_AUDIT", *(["ALL"] if "--all" in sys.argv else args)]) + ".csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["level", "platform", "file", "romm_title", "title_from_file", "reason", "rom_id", "link"])
        for level, p, why, r in rows:
            w.writerow([level, p, r["fs_name"], r["name"], display_title(r["fs_name_no_ext"] or r["fs_name"]),
                        why, r["id"], f"{base}/rom/{r['id']}" if base else ""])
    print(f"{len(rows)} titles to look at -> {out}")

if __name__ == "__main__":
    main()
