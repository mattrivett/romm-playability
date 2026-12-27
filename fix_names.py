#!/usr/bin/env python3
"""fix_names.py - correct wrong RomM titles, from a list a person approved.

RomM cannot lock a title, so a metadata scan can undo a correction. The approved titles
live in overrides/titles.tsv; run this again after a scan to put back what changed.

  1. python3 fix_names.py --propose [platform ...]
         suggest a title for every "wrong" and "language" finding of audit_names.py
         -> reports/csv/TITLE_FIXES.csv
  2. put yes in the approve column (and edit new_title if needed), then
     python3 fix_names.py --accept        -> adds those rows to overrides/titles.tsv
  3. python3 fix_names.py                 -> shows what would change in RomM
     python3 fix_names.py --apply         -> changes it (also needs dry_run: false)
         --only TEXT   just the files whose name contains TEXT

Only the title is sent. RomM's save also cleans up the file name and would rename the
file on disk if that changed anything, so files it would rename are skipped.
"""
import csv, json, os, re, sys, time

import apply as safety
import audit_names

ROOT = os.path.dirname(os.path.abspath(__file__))
LEDGER = f"{ROOT}/overrides/titles.tsv"
PROPOSALS = f"{ROOT}/reports/csv/TITLE_FIXES.csv"
LOG = f"{ROOT}/state/title_changes.log"
HEADER = "platform\tfile\ttitle\tnote"

def rename_risk(fs_name):
    """True when RomM's sanitize_filename() might change this name (checked in 5.5.2)."""
    return bool(re.search(r'[\\/:*?"<>|\x00-\x1f\x7f-\x9f]', fs_name)) or fs_name != fs_name.strip()

def read_ledger(path=None):
    """{(platform, file): title}; the last line for a file wins."""
    out = {}
    path = path or LEDGER
    if not os.path.exists(path): return out
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#") or line == HEADER: continue
            cols = line.split("\t")
            if len(cols) < 3 or not all(c.strip() for c in cols[:3]):
                raise SystemExit(f"{path}:{n}: need platform, file and title separated by tabs")
            out[cols[0], cols[1]] = cols[2].strip()
    return out

def cached(platforms):
    lists = {}
    for p in platforms:
        path = f"{ROOT}/cache/roms_{p}.json"
        if not os.path.exists(path): raise SystemExit(f"{path} missing - run: python3 audit_names.py --fetch {p}")
        with open(path) as f: lists[p] = json.load(f)
    return lists

def propose(platforms):
    known = read_ledger()
    rows = [x for x in audit_names.audit(cached(platforms)) if x[0] in ("wrong", "language")]
    os.makedirs(os.path.dirname(PROPOSALS), exist_ok=True)
    n = 0
    with open(PROPOSALS, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["approve", "platform", "file", "romm_title", "new_title", "reason"])
        for _, p, why, r in rows:
            if (p, r["fs_name"]) in known: continue
            w.writerow(["", p, r["fs_name"], r["name"], audit_names.display_title(r["fs_name_no_ext"] or r["fs_name"]), why])
            n += 1
    print(f"{n} suggested titles -> {PROPOSALS}")

def accept():
    known = read_ledger()
    with open(PROPOSALS, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["approve"].strip().lower() in ("yes", "y", "x")]
    new = [r for r in rows if known.get((r["platform"], r["file"])) != r["new_title"].strip()]
    if any(not r["new_title"].strip() or "\t" in r["new_title"] for r in new):
        raise SystemExit("an approved row has an empty new_title or a tab in it; nothing added")
    fresh = not os.path.exists(LEDGER)
    with open(LEDGER, "a", encoding="utf-8") as f:
        if fresh: f.write(HEADER + "\n")
        for r in new:
            f.write(f"{r['platform']}\t{r['file']}\t{r['new_title'].strip()}\twas: {' '.join(r['romm_title'].split())}\n")
    print(f"{len(new)} approved titles added to {LEDGER}")

def plan(wanted, lists, get):
    """[(platform, live rom, title)] to change, and [(platform, file, problem)]. `get` reads one live rom."""
    ids = {(p, r["fs_name"]): r["id"] for p, roms in lists.items() for r in roms}
    todo, problems = [], []
    for (p, fs), title in wanted.items():
        if (p, fs) not in ids:
            problems.append((p, fs, "not in the cached rom list; run audit_names.py --fetch")); continue
        live = get(ids[p, fs])
        if live["fs_name"] != fs: problems.append((p, fs, "RomM has another file under this id; run audit_names.py --fetch"))
        elif live["name"] == title: continue
        elif rename_risk(fs): problems.append((p, fs, "skipped: saving would rename the file on disk"))
        else: todo.append((p, live, title))
    return todo, problems

def write(p, live, title, call):
    """Set one title, then check that RomM changed the title and nothing we rely on."""
    before = live["name"]
    call("PUT", f"/api/roms/{live['id']}", form={"name": title})
    now = call("GET", f"/api/roms/{live['id']}")
    changed = [k for k in ("fs_name", "url_cover", "igdb_id", "ss_id", "launchbox_id", "hasheous_id", "ra_id")
               if now.get(k) != live.get(k)]
    if now["name"] != title or changed:
        raise SystemExit(f"STOPPED after {live['fs_name']}: title is {now['name']!r}, also changed: {changed or 'nothing'}")
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("\t".join([time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), p, str(live["id"]), live["fs_name"], before, title]) + "\n")

def main():
    argv, only = sys.argv[1:], None
    if "--only" in argv:
        i = argv.index("--only")
        if i + 1 >= len(argv): raise SystemExit("--only needs a text")
        only = argv[i + 1]; del argv[i:i + 2]
    flags, platforms = {a for a in argv if a.startswith("--")}, [a for a in argv if not a.startswith("--")]
    if flags - {"--propose", "--accept", "--apply"} or len(flags) > 1: raise SystemExit(__doc__)
    if "--accept" in flags: return accept()
    if "--propose" in flags: return propose(platforms or audit_names.managed())
    wanted = {k: t for k, t in read_ledger().items()
              if (not platforms or k[0] in platforms) and (not only or only.lower() in k[1].lower())}
    if not wanted: raise SystemExit("no approved titles match; see --propose and --accept")
    if not safety.TOKEN: raise SystemExit("ROMM_API_TOKEN is not set")
    todo, problems = plan(wanted, cached(sorted({p for p, _ in wanted})), lambda i: safety.romm("GET", f"/api/roms/{i}"))
    for p, fs, why in problems: print(f"  ! {p}: {fs}: {why}")
    for p, live, title in todo: print(f"  {p}: {live['name']}  ->  {title}   [{live['fs_name']}]")
    print(f"{len(wanted)} approved titles: {len(todo)} to change, {len(problems)} problems, "
          f"{len(wanted) - len(todo) - len(problems)} already right")
    if "--apply" not in flags or safety.load_cfg()["dry_run"]:
        print("nothing written (needs --apply and dry_run: false)"); return
    for p, live, title in todo: write(p, live, title, safety.romm)
    print(f"{len(todo)} titles changed and checked; old titles are in {LOG}")

if __name__ == "__main__":
    main()
