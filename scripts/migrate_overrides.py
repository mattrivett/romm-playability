#!/usr/bin/env python3
"""One-shot: convert overrides/<p>_review.tsv from rom_id keys to stable keys.

Old format (no header):  action<TAB>rom_id<TAB>src_title
New format (header):     action<TAB>key<TAB>src_title<TAB>note    (see overrides.py)

Each rom_id is resolved through cache/roms_<p>.json (run fetch_romm.py first so
ids are current). Rows whose id is no longer in the cache keep an id: key and
are flagged; they show up as STALE in match3 output.

Usage: python3 scripts/migrate_overrides.py [--dry-run] [platform ...]
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import overrides  # noqa: E402


def migrate(platform, dry):
    p = overrides.path_for(platform)
    text = open(p, encoding="utf-8").read().splitlines()
    data = [l for l in text if l.strip() and not l.lstrip().startswith("#")]
    if data and data[0].split("\t")[:2] == ["action", "key"]:
        print(f"{platform}: already migrated")
        return
    comments = [l.lstrip("# ").rstrip() for l in text if l.lstrip().startswith("#")]
    roms = {r["id"]: r for r in json.load(open(f"{ROOT}/cache/roms_{platform}.json"))}
    names = {}
    for r in roms.values():
        names.setdefault(r.get("fs_name"), []).append(r["id"])
    rules, unresolved, ambiguous = [], 0, 0
    for l in data:
        parts = l.split("\t")
        action, rid = parts[0].strip(), int(parts[1])
        src = parts[2] if len(parts) > 2 else ""
        r = roms.get(rid)
        if r and r.get("fs_name"):
            key, note = f"file:{r['fs_name']}", ""
            if len(names.get(r["fs_name"], [])) > 1:
                ambiguous += 1
                note = f"file name shared by roms {names[r['fs_name']]}"
        else:
            key, note = f"id:{rid}", "rom id not in cache at migration"
            unresolved += 1
        rules.append({"action": action, "key": key, "src_title": src, "note": note})
    comments.append("migrated from rom_id keys by scripts/migrate_overrides.py")
    print(f"{platform}: {len(rules)} rules, {unresolved} unresolved (kept id:), "
          f"{ambiguous} with shared file names")
    if not dry:
        overrides.write(platform, rules, comment="\n".join(comments))


def main():
    dry = "--dry-run" in sys.argv
    plats = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not plats:
        plats = sorted(os.path.basename(f)[:-len("_review.tsv")]
                       for f in glob.glob(f"{ROOT}/overrides/*_review.tsv"))
    for p in plats:
        migrate(p, dry)


if __name__ == "__main__":
    main()
