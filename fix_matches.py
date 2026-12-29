#!/usr/bin/env python3
"""fix_matches.py - correct wrong metadata matches in RomM, from rows a person approved.

  1. python3 find_matches.py [platform ...]     lists the problems and the fixes it found
  2. put yes in the approve column of the rows to fix (the id columns may be edited)
  3. python3 fix_matches.py                     shows what would change in RomM
     python3 fix_matches.py --apply             changes it (also needs dry_run: false)
         --list FILE   read this list instead of reports/csv/MATCH_FIXES.csv
         --only TEXT   just the files whose name contains TEXT

Titles are kept. RomM fetches the summary, cover and screenshots of a new match itself. Each
game's full record is saved in state/match_backups/ first, and the run stops at the first game
that does not come out as expected. Files RomM would rename on disk are skipped (see fix_names.py).
"""
import csv, json, os, sys, time

import apply as safety
from find_matches import no_cover
from fix_names import rename_risk

ROOT = os.path.dirname(os.path.abspath(__file__))
LIST = f"{ROOT}/reports/csv/MATCH_FIXES.csv"
BACKUPS = f"{ROOT}/state/match_backups"
LOG = f"{ROOT}/state/match_changes.log"
SET = ("ss_id", "launchbox_id", "sgdb_id")
CLEAR = ("igdb_id", "hasheous_id", "ra_id", "tgdb_id") + SET
IDS = CLEAR + ("moby_id", "flashpoint_id", "hltb_id", "gamelist_id", "libretro_id")

COVER_HOST = {"igdb_id": "igdb.com", "ra_id": "retroachievements.org", "sgdb_id": "steamgriddb.com",
              "ss_id": "screenscraper", "launchbox_id": "launchbox-app.com"}

def number(v):
    return int(v) if v else None

def approved(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["approve"].strip().lower() in ("yes", "y", "x")]
    for r in rows:
        bad = [k for k in r["clear_ids"].split() if k not in CLEAR]
        bad += [k for k in SET if r[k] not in ("", "keep") and not r[k].isdigit()]
        if bad or not r["rom_id"].isdigit() or "igdb_id" not in r:
            raise SystemExit(f"{path}: {r['file']}: cannot read {bad or 'the row'}; run find_matches.py again. Nothing changed")
    return rows

def wrong_cover(live, form):
    """The cover came from a match that this change clears or replaces."""
    return any(k in form and host in (live.get("url_cover") or "") for k, host in COVER_HOST.items())

def changes(row, live):
    """The form fields that turn the live record into the approved one."""
    form = {k: "" for k in row["clear_ids"].split()}
    form.update({k: row[k] for k in SET if row[k] not in ("", "keep")})
    form = {k: v for k, v in form.items() if live.get(k) != number(v)}
    fetched = row.get("cover_from") == "ScreenScraper" and (form.get("ss_id") or form.get("launchbox_id"))
    if row["cover_link"] and (no_cover(live) or wrong_cover(live, form)) and not fetched:
        # RomM only fetches a cover for a new match, and may pick another region's from LaunchBox
        form["url_cover"] = row["cover_link"]
    elif row.get("cover_from") == "ScreenScraper" and no_cover(live) and not form.get("ss_id"):
        # the match was right already, so RomM fetches nothing; its record has the link (never put it in a list: it holds a password)
        link = (live.get("ss_metadata") or {}).get("box2d_url")
        if link: form["url_cover"] = link
    return form

def plan(rows, get):
    """[(row, live rom, form)] to change, and [(file, problem)]"""
    todo, problems = [], []
    for row in rows:
        live = get(row["rom_id"])
        form = changes(row, live)
        if live["fs_name"] != row["file"]: problems.append((row["file"], "RomM has another file under this id; run find_matches.py again"))
        elif not form: continue
        elif live.get("igdb_id") != number(row["igdb_id"]): problems.append((row["file"], "its match changed since the list was made; run find_matches.py again"))
        elif rename_risk(live["fs_name"]): problems.append((row["file"], "skipped: saving would rename the file on disk"))
        else: todo.append((row, live, form))
    return todo, problems

def unexpected(live, form, now):
    """What is different from the approved change; empty when all is well."""
    bad = [k for k in IDS if now.get(k) != (number(form[k]) if k in form else live.get(k))]
    bad += [k for k in ("name", "fs_name", "platform_id") if now.get(k) != live.get(k)]
    if "url_cover" in form and now.get("url_cover") != form["url_cover"]: bad.append("url_cover")
    # RomM keeps a new id even when its provider returned nothing
    bad += [f"{k}: no data came back" for k in ("ss_id", "launchbox_id") if form.get(k) and not now.get(k[:-2] + "metadata")]
    if now.get("path_cover_small") is None or (now.get("path_cover_small") == "" and live.get("path_cover_small")): bad.append("cover is gone")
    return bad

def write(row, live, form, call):
    os.makedirs(BACKUPS, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H%M%SZ", time.gmtime())
    with open(f"{BACKUPS}/{live['id']}_{stamp}.json", "w") as f: json.dump(live, f)
    call("PUT", f"/api/roms/{live['id']}", form={"name": live["name"], **form})
    now = call("GET", f"/api/roms/{live['id']}")
    bad = unexpected(live, form, now)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("\t".join([stamp, row["platform"], str(live["id"]), live["fs_name"], " ".join(
            f"{k}:{live.get(k)}->{v or None}" for k, v in form.items() if k != "url_cover"), "UNEXPECTED " + ", ".join(bad) if bad else "ok"]) + "\n")
    if bad: raise SystemExit(f"STOPPED after {live['fs_name']}: {', '.join(bad)}. Its old record is in {BACKUPS}")
    return now

def main():
    argv, opt = sys.argv[1:], {"--list": LIST, "--only": ""}
    for k in opt:
        if k in argv:
            i = argv.index(k)
            if i + 1 >= len(argv): raise SystemExit(f"{k} needs a value")
            opt[k] = argv[i + 1]; del argv[i:i + 2]
    if set(argv) - {"--apply"}: raise SystemExit(__doc__)
    if not safety.TOKEN: raise SystemExit("ROMM_API_TOKEN is not set")
    rows = [r for r in approved(opt["--list"]) if opt["--only"].lower() in r["file"].lower()]
    if not rows: raise SystemExit("no approved rows match; put yes in the approve column first")
    todo, problems = plan(rows, lambda i: safety.romm("GET", f"/api/roms/{i}"))
    for fs, why in problems: print(f"  ! {fs}: {why}")
    for row, live, form in todo:
        print(f"  {row['platform']}: {live['name']}   [{live['fs_name']}]")
        print("      " + ", ".join(f"{k} {live.get(k) or 'none'} -> {v or 'none'}" if k != "url_cover" else "new cover" for k, v in form.items()))
    print(f"{len(rows)} approved: {len(todo)} to change, {len(problems)} problems, {len(rows) - len(todo) - len(problems)} already right")
    if "--apply" not in argv or safety.load_cfg()["dry_run"]:
        print("nothing written (needs --apply and dry_run: false)"); return
    for row, live, form in todo:
        now = write(row, live, form, safety.romm)
        print(f"  done: {live['name']}" + ("   (still has no cover)" if no_cover(now) else ""), flush=True)
    print(f"{len(todo)} matches changed and checked; old records are in {BACKUPS}")

if __name__ == "__main__":
    main()
