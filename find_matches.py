#!/usr/bin/env python3
"""find_matches.py - list RomM games with another game's metadata match or no cover. Read-only.

  python3 find_matches.py [platform ...]    default: the platforms this tool manages
  python3 find_matches.py --count wii       only count the problems, without looking up fixes
  python3 find_matches.py --no-covers ps2   leave out the games that only lack a cover (often hundreds)
  python3 find_matches.py --discs xbox      also look for covers of magazine and demo discs (rarely found)

Problems it reports:
  wrong-match   the file shares its IGDB id with a file of another title, and the id belongs to that one
  shared-match  files of different titles share an IGDB id, and it fits none of them by name
  no-cover      RomM shows no cover, or RetroAchievements' "No Screenshot Found" picture

For each it asks RomM's own match search for a record whose name equals the file's title, and
writes reports/csv/MATCH_FIXES.csv (MATCH_FIXES_<platforms>.csv when platforms are named) with
an approve column for fix_matches.py; a yes stays when the list is made again and the row is the
same. In the id columns "keep" means RomM already has the right one. Only searches are sent to RomM.
"""
import csv, json, os, re, sys, time
from urllib.parse import unquote
from collections import Counter, defaultdict

import apply as safety
import audit_names as names
from match3 import NONGAME_RE, norm_title, number_conflict, title_numbers

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = f"{ROOT}/cache/match_search.json"
PLACEHOLDER = "/Images/000002.png"                    # RetroAchievements' "No Screenshot Found"
LINKED = ("ra_id", "sgdb_id", "tgdb_id", "ss_id", "launchbox_id")   # ids that follow a wrong match
FIELDS = ["approve", "platform", "file", "romm_title", "problem", "belongs_to", "clear_ids", "found",
          "ss_id", "launchbox_id", "sgdb_id", "cover_from", "cover_region", "cover_link", "igdb_id", "rom_id", "link"]

QUIET = 15                                            # searches in a row without any ScreenScraper answer
PRESENTS = re.compile(r"^(abc|walt disney pictures(?: presents)?) (?=\S)", re.I)   # not part of the providers' titles
# the providers often leave these out, but not always
BRAND = re.compile(r"^(disney\W?pixar|disney|pixar|dreamworks|nickelodeon|cartoon network|tom clancy)(?:'s)? (?=[^\W_])", re.I)

def title(r):
    return PRESENTS.sub("", names.title_of(r))

def slug_title(slug):
    """'dance-dance-revolution--1' -> 'dance dance revolution'"""
    return re.sub(r"--\d+$", "", slug or "").replace("-", " ")

def fits(r, name):
    """The name is this file's title, or its title without an edition."""
    t = title(r)
    if names.same(t, name) or names.same(names.EDITION_RE.sub("", t), name): return True
    # "Muppets - Party Cruise" is "Jim Henson's Muppets Party Cruise"
    return any(b.endswith("s " + a) and len(a.split()) > 2 for a in names.forms(t) for b in names.forms(name))

def no_cover(r):
    return not r.get("path_cover_small") or (r.get("url_cover") or "").endswith(PLACEHOLDER)

def find(roms):
    """[(rom, problem, title of the real owner, [ids to clear])]; the owner may be on another platform"""
    groups, out, seen = defaultdict(list), [], set()
    for r in roms:
        if r.get("igdb_id"): groups[r["igdb_id"]].append(r)
    for rs in groups.values():
        if all(fits(r, title(rs[0])) or fits(rs[0], title(r)) for r in rs): continue
        real = {slug_title(r["slug"]) for r in rs if r.get("slug") and fits(r, slug_title(r["slug"]))}
        owners = [r for r in rs if any(fits(r, t) for t in real)]
        for r in rs:
            if r in owners: continue
            clear = ["igdb_id"] + ["hasheous_id"] * bool(r.get("hasheous_id"))
            clear += [k for k in LINKED if r.get(k) and any(o.get(k) == r[k] for o in owners)]
            seen.add(r["id"])
            out.append((r, "wrong-match" if owners else "shared-match",
                        title(owners[0]) if owners else slug_title(r.get("slug")), clear if owners else []))
    out += [(r, "no-cover", "", []) for r in roms if r["id"] not in seen and no_cover(r)]
    return out

def pick(t, hits):
    """Merge the search hits whose name is this title; None when there is none."""
    best = {}
    for h in hits:
        if not names.same(t, h["name"]) or number_conflict(title_numbers(t), title_numbers(h["name"])): continue
        best.setdefault("name", h["name"])
        for k in ("ss_id", "launchbox_id", "sgdb_id"):
            if h.get(k): best.setdefault(k, h[k])
        for source, k in (("ScreenScraper", "ss"), ("LaunchBox", "launchbox"), ("SteamGridDB", "sgdb")):
            if h.get(f"{k}_url_cover"): best.setdefault("covers", {}).setdefault(source, h[f"{k}_url_cover"])
    if "ScreenScraper" in best.get("covers", {}):         # its links hold a password, so keep only the region
        region = re.search(r"\(([a-z]+)\)", unquote(best["covers"]["ScreenScraper"]))
        best["covers"]["ScreenScraper"] = ""
        if region: best["region"] = region.group(1)
    return best or None

def is_disc(r):
    """A magazine or demo disc by its own title; a "(Demo)" of one game can still have that game's cover."""
    return bool(NONGAME_RE.search(norm_title(names.title_of(r))))

def shown_title(r):
    return PRESENTS.sub("", names.display_title(r["fs_name_no_ext"] or r["fs_name"]))

def terms(r):
    """ScreenScraper matches the exact text and writes "Main : Sub", so also try the parts and the longest words."""
    shown = shown_title(r)
    parts = re.split(r": | - ", shown)
    words = sorted((w for w in re.findall(r"[^\W_]+", names.strip_brand(names.norm_title(shown)) or shown) if len(w) > 3), key=len, reverse=True)
    return list(dict.fromkeys([shown, BRAND.sub("", shown), *(parts[:0:-1] + parts[:1] if len(parts) > 1 else []), *words[:2]]))

def search(r, call):
    """(record or None, whether ScreenScraper answered with any game at all)"""
    t, hits = title(r), []
    for term in terms(r):
        for attempt in range(2):
            try:
                hits += call("GET", "/api/search/roms", params={"rom_id": r["id"], "search_by": "name", "search_term": term})
                break
            except OSError:
                if attempt: raise
                time.sleep(5)
        best = pick(t, hits)
        if best and best.get("ss_id") and best.get("launchbox_id"): break
    return pick(t, hits), any(h.get("ss_id") for h in hits)

def live_roms(pid):
    roms = []
    while True:
        d = safety.romm("GET", "/api/roms", params={"platform_ids": pid, "limit": 250, "offset": len(roms)})
        roms += d["items"]
        if not d["items"] or len(roms) >= d["total"]: return roms

def row(p, r, problem, owner, clear, hit):
    hit = hit or {}
    source = next((s for s in ("ScreenScraper", "LaunchBox", "SteamGridDB") if s in hit.get("covers", {})), "")
    new = {k: "keep" if hit.get(k) and hit[k] == r.get(k) else hit.get(k, "") for k in ("ss_id", "launchbox_id", "sgdb_id")}
    clear = [k for k in clear if new.get(k) != "keep"]
    return dict(approve="", platform=p, file=r["fs_name"], romm_title=r["name"], problem=problem, belongs_to=owner,
                clear_ids=" ".join(clear), found=hit.get("name", ""), **new, cover_from=source,
                cover_region=(hit.get("region") or "?") if source == "ScreenScraper" else "?" if source else "",
                cover_link=next((u for u in hit.get("covers", {}).values() if u), ""),
                igdb_id=r.get("igdb_id") or "", rom_id=r["id"], link=f"{safety.BASE}/rom/{r['id']}")

def keep_approvals(rows, path):
    """Carry over the approve column from the previous list, for rows that did not change."""
    if not os.path.exists(path): return
    with open(path, newline="", encoding="utf-8-sig") as f:
        old = {(o["platform"], o["file"]): o for o in csv.DictReader(f)}
    for r in rows:
        o = old.get((r["platform"], r["file"]), {})
        if o.get("approve") and all(str(r[k]) == o.get(k) for k in FIELDS[1:]): r["approve"] = o["approve"]

def main():
    args = sys.argv[1:]
    count, named = "--count" in args, [a for a in args if not a.startswith("--")]
    if set(args) - set(named) - {"--count", "--no-covers", "--discs"}: raise SystemExit(__doc__)
    if not safety.TOKEN: raise SystemExit("ROMM_API_TOKEN is not set")
    ids = names.romm_platforms()
    platforms = named or names.managed()
    if set(platforms) - set(ids): raise SystemExit(f"not in RomM: {', '.join(sorted(set(platforms) - set(ids)))}")
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    quiet = []
    rows, lists = [], {p: live_roms(ids[p]) for p in dict.fromkeys(platforms + names.managed())}
    everything = find([r for roms in lists.values() for r in roms])
    for p in platforms:
        mine = {r["id"] for r in lists[p]}
        found = [x for x in everything if x[0]["id"] in mine and not ("--no-covers" in args and x[1] == "no-cover")]
        print(f"{p}: " + (" ".join(f"{k}={n}" for k, n in Counter(x[1] for x in found).items()) or "nothing"), flush=True)
        if count: continue
        if "--discs" not in args:
            games = [x for x in found if x[1] != "no-cover" or not is_disc(x[0])]
            if len(games) < len(found): print(f"  {len(found) - len(games)} magazine and demo discs without a cover left out (--discs to include them)")
            found = games
        for r, problem, owner, clear in found:
            branded = BRAND.match(shown_title(r)) or r["fs_name"].lower().startswith("walt disney pictures")
            key = f"{r['id']}|{r['fs_name']}" + "|brand" * bool(branded)      # searched before brands were left out: look again
            if key not in cache:
                cache[key], answered = search(r, safety.romm)
                quiet = [] if answered else quiet + [key]
                if len(quiet) == QUIET:                   # RomM hides a used-up quota as "no matches"
                    for k in quiet: cache.pop(k)
                tmp = CACHE + ".tmp"
                with open(tmp, "w") as f: json.dump(cache, f)
                os.replace(tmp, CACHE)
                if len(quiet) == QUIET:
                    raise SystemExit(f"STOPPED: ScreenScraper found nothing for {QUIET} games in a row; its daily quota may be used up. "
                                     "Run this again later; it goes on from here")
            rows.append(row(p, r, problem, owner, clear, cache[key]))
    if count: return
    out = f"{ROOT}/reports/csv/MATCH_FIXES{'_' + '_'.join(named) if named else ''}.csv"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    keep_approvals(rows, out)
    order = ("wrong-match", "shared-match", "no-cover")
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, FIELDS); w.writeheader()
        w.writerows(sorted(rows, key=lambda x: (order.index(x["problem"]), not x["found"], x["platform"], x["file"])))
    print(f"{len(rows)} games, {sum(bool(x['found']) for x in rows)} with an exact match found -> {out}")

if __name__ == "__main__":
    main()
