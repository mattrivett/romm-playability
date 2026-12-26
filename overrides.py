"""Human verdict ledger: overrides/<platform>_review.tsv

Format (tab-separated, header line required, '#' comments allowed):

  action<TAB>key<TAB>src_title<TAB>note
  force   file:Dot Hack GU Volume 1 - Rebirth (USA).chd   Dot Hack GU Volume 1 - Rebirth
  block   file:Action Man (USA).iso

  action     force | block
  key        how the rom is identified — stable across RomM rescans:
               file:<fs_name>   exact RomM file name (default; human-readable)
               sha1:<hex> / md5:<hex> / crc:<hex>   survive renames; only when
                                RomM has hashes for the platform
               id:<rom_id>      legacy; breaks if RomM renumbers roms
  src_title  force only: the source-list title to use (any spelling that
             normalizes to a source title)
  note       free text, ignored

Keys that match no rom are reported as STALE (rename/rescan/removal), and a
force whose src_title is not in the source is reported, never silently dropped.
"""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
HEADER = "action\tkey\tsrc_title\tnote"
ACTIONS = ("force", "block")
KEY_KINDS = ("file", "sha1", "md5", "crc", "id")


def path_for(platform):
    return f"{ROOT}/overrides/{platform}_review.tsv"


def rom_keys(r):
    keys = []
    if r.get("fs_name"):
        keys.append(f"file:{r['fs_name']}")
    for k in ("sha1", "md5", "crc"):
        if r.get(k):
            keys.append(f"{k}:{str(r[k]).lower()}")
    keys.append(f"id:{r['id']}")
    return keys


def normalize_key(key):
    kind, _, val = key.partition(":")
    if kind in ("sha1", "md5", "crc"):
        return f"{kind}:{val.strip().lower()}"
    if kind == "id":
        return f"id:{int(val)}"
    return key  # file: names are matched verbatim


def load(platform):
    """Return list of rule dicts: {action, key, src_title, note, line}."""
    p = path_for(platform)
    if not os.path.exists(p):
        return []
    rules, saw_header = [], False
    with open(p, encoding="utf-8") as f:
        lines = f.read().splitlines()
    for n, raw in enumerate(lines, 1):
        line = raw.rstrip("\n").rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not saw_header:
            if line.split("\t")[:2] != ["action", "key"]:
                raise SystemExit(f"{p}:{n}: missing header line (action/key/src_title/note); "
                                 f"old rom_id format? run scripts/migrate_overrides.py")
            saw_header = True
            continue
        parts = line.split("\t") + ["", "", ""]
        action, key, src, note = parts[0].strip(), parts[1].strip(), parts[2], parts[3]
        if action not in ACTIONS:
            raise SystemExit(f"{p}:{n}: unknown action {action!r} (use force|block)")
        if key.partition(":")[0] not in KEY_KINDS or not key.partition(":")[2]:
            raise SystemExit(f"{p}:{n}: bad key {key!r} (use file:/sha1:/md5:/crc:/id:)")
        if action == "force" and not src.strip():
            raise SystemExit(f"{p}:{n}: force needs a src_title")
        rules.append({"action": action, "key": normalize_key(key),
                      "src_title": src.replace("\\n", "\n"), "note": note, "line": n})
    return rules


def resolve(rules, roms):
    """Map rules onto roms. Returns (forced {rom_id: src_title}, blocked {rom_id},
    problems [dict]).

    The ledger is append-only: when several rules hit the same rom, the LAST one
    wins (a later "force" replaces an earlier "block" and vice versa), and the
    superseded rules are reported as problems of kind "superseded" for audit."""
    index = {}
    for r in roms:
        for k in rom_keys(r):
            index.setdefault(k, []).append(r["id"])
    latest, problems = {}, []
    for rule in rules:
        ids = index.get(rule["key"], [])
        if not ids:
            problems.append({"kind": "stale-key", **rule})
            continue
        for rid in ids:
            if rid in latest and latest[rid]["action"] != rule["action"]:
                problems.append({"kind": "superseded", "rom_id": rid,
                                 "line": latest[rid]["line"], "by_line": rule["line"],
                                 "note": f"{latest[rid]['action']} replaced by {rule['action']}"})
            latest[rid] = rule
    forced = {rid: r["src_title"] for rid, r in latest.items() if r["action"] == "force"}
    blocked = {rid for rid, r in latest.items() if r["action"] == "block"}
    return forced, blocked, problems


def append(platform, action, key, src_title="", note=""):
    """Append one rule to the ledger (creating it with a header if needed).
    Validates like load(); never rewrites existing rows."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    kind, _, val = key.partition(":")
    if kind not in KEY_KINDS or not val:
        raise ValueError(f"bad key {key!r}")
    if action == "force" and not (src_title or "").strip():
        raise ValueError("force needs a src_title")
    for field in (key, src_title, note):
        if "\t" in (field or "") or "\n" in (field or ""):
            raise ValueError("fields may not contain tabs or newlines")
    p = path_for(platform)
    new = not os.path.exists(p)
    line = "\t".join([action, normalize_key(key), src_title or "", note or ""]).rstrip("\t")
    with open(p, "a", encoding="utf-8") as f:
        if new:
            f.write(HEADER + "\n")
        f.write(line + "\n")
    return line


def write(platform, rules, comment=None):
    p = path_for(platform)
    lines = []
    if comment:
        lines += [f"# {c}" for c in comment.splitlines()]
    lines.append(HEADER)
    for r in rules:
        lines.append("\t".join([r["action"], r["key"], r.get("src_title", "") or "",
                                r.get("note", "") or ""]).rstrip("\t"))
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, p)
