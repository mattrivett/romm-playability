#!/usr/bin/env python3
"""Apply stage: create public virtual collections + sync membership in RomM.
OPT-IN ONLY.

Refuses to run unless ALL hold:
  1. --apply flag passed
  2. config.yaml safety.dry_run == false
  3. collections it may touch are ONLY ones it created itself (tracked in state/)
  4. never touches: rom deletion (no code path), collection ids listed in
     safety.existing_collection_ids

Writes (RomM 5.x reality: rom "tags" are metadata-derived and NOT writable,
so membership is explicit):
  - one public virtual collection per platform tier (created once)
  - membership diffed against state/<platform>.json via
    POST/DELETE /api/collections/{id}/roms  {rom_ids:[...]}

Read config.yaml; requires cache + reports present (run fetch + match first).
"""
import json
import os, re, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
import plat_config
BASE = plat_config.base_url()
TOKEN = os.environ.get("ROMM_API_TOKEN", "")

def load_cfg():
    import os.path
    path = f"{ROOT}/config.local.yaml" if os.path.exists(f"{ROOT}/config.local.yaml") else f"{ROOT}/config.yaml"
    # strip comments, then match only at line start (a comment can't flip the gate)
    lines = [re.sub(r"\s+#.*$", "", l) for l in open(path).read().splitlines()]
    lines = [l for l in lines if not l.lstrip().startswith("#")]
    txt = "\n".join(lines)
    vals = re.findall(r"^\s*dry_run:\s*(true|false)\s*$", txt, re.M)
    # fail-safe: missing, or ANY true => dry run
    dry = (not vals) or any(v == "true" for v in vals)
    m2 = re.search(r"^\s*existing_collection_ids:\s*\[([^\]]*)\]", txt, re.M)
    frozen = [int(x) for x in re.findall(r"\d+", m2.group(1))] if m2 else []
    return {"dry_run": dry, "existing_collection_ids": frozen}

# sources where absence is not evidence of breakage (see AGENTS.md: PCSX2)
NO_BROKEN_COLLECTION = {"ps2"}
MAX_SHRINK = 0.30   # abort if a tier loses more than this fraction of members in one run
MIN_PREV = 20       # ...only enforced when the tier had at least this many members

def save_state(state_path, state):
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    tmp = state_path + ".tmp"
    json.dump(state, open(tmp, "w"), indent=1)
    os.replace(tmp, state_path)

def shrink_violation(prev_n, new_n):
    """True when a sync would remove an implausible share of a tier (bad fetch/match)."""
    return prev_n >= MIN_PREV and (prev_n - new_n) / prev_n > MAX_SHRINK

def romm(method, path, body=None, form=None, params=None):
    url = BASE + path
    if params: url += "?" + urllib.parse.urlencode(params)
    headers = {"Authorization": f"Bearer {TOKEN}", "User-Agent": "openclaw-playability-pipeline/1.0"}
    data = None
    if body is not None:
        data = json.dumps(body).encode(); headers["Content-Type"] = "application/json"
    if form is not None:
        import urllib.parse as up
        data = up.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        t = r.read().decode()
        return json.loads(t) if t else None

def get_collection(cid):
    """Live collection from RomM, or None if it no longer exists (404)."""
    import urllib.error
    try:
        return romm("GET", f"/api/collections/{cid}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def build_plan(platform, rep, state, cfg):
    """Reconcile desired membership against what RomM ACTUALLY holds (not state/).

    Returns a list of per-tier dicts. Read-only: only GETs. Aborts (SystemExit)
    on anything unsafe: frozen ids, a tracked id that now carries a different
    name (not ours any more), or an implausible shrink.
    """
    want = {"playable": set(), "partial": set(), "broken": set()}
    for r in rep["results"]:
        if r["tier"] in want: want[r["tier"]].add(r["rom_id"])
    names = {"playable": f"{platform.upper()} - Playable", "partial": f"{platform.upper()} - Partial",
             "broken": f"{platform.upper()} - Not Playable"}
    plan = []
    for tier, name in names.items():
        cid = state["collection_ids"].get(tier)
        if cid is not None and cid in cfg["existing_collection_ids"]:
            raise SystemExit(f"SAFETY: state tracks frozen collection id {cid}; aborting")
        live, note = None, None
        if cid is not None:
            live = get_collection(cid)
            if live is None:
                note = f"tracked collection {cid} no longer exists in RomM -> will recreate"
                cid = None
            elif live.get("name") != name:
                raise SystemExit(f"SAFETY: collection {cid} is now named {live.get('name')!r}, expected "
                                 f"{name!r}; it may not be ours any more. Fix state/{platform}.json.")
        if cid is None and tier == "broken" and platform in NO_BROKEN_COLLECTION:
            plan.append({"tier": tier, "name": name, "skip": f"{platform} source is a tested-working "
                         f"list; absence != broken"})
            continue
        actual = set(live.get("rom_ids") or []) if live else set()
        tracked = set(state["members"].get(tier, [])) if live else set()
        plan.append({"tier": tier, "name": name, "cid": cid, "note": note,
                     "actual": actual, "want": want[tier],
                     "add": sorted(want[tier] - actual), "remove": sorted(actual - want[tier]),
                     "drift_extra": sorted(actual - tracked), "drift_missing": sorted(tracked - actual)})
    return plan


def print_plan(platform, plan):
    for t in plan:
        if t.get("skip"):
            print(f"  {t['name']}: skip ({t['skip']})"); continue
        where = f"id={t['cid']}" if t["cid"] is not None else "NEW (would create, public)"
        print(f"  {t['name']} [{where}]: RomM has {len(t['actual'])}, want {len(t['want'])} "
              f"-> +{len(t['add'])} / -{len(t['remove'])}")
        if t.get("note"): print(f"    note: {t['note']}")
        if t["drift_extra"] or t["drift_missing"]:
            print(f"    drift vs state/: {len(t['drift_extra'])} in RomM but not recorded, "
                  f"{len(t['drift_missing'])} recorded but missing in RomM (manual edits?) "
                  f"- RomM wins; they are reconciled by this sync")


def main():
    platform = sys.argv[1] if len(sys.argv) > 1 else "ps2"
    apply_flag = "--apply" in sys.argv
    allow_shrink = "--allow-shrink" in sys.argv
    cfg = load_cfg()
    writing = apply_flag and not cfg["dry_run"]
    print(f"safety: dry_run={cfg['dry_run']} apply_flag={apply_flag} "
          f"frozen_collection_ids={cfg['existing_collection_ids']}")
    if not TOKEN:
        if not writing:
            print("SAFETY: not applying; no ROMM_API_TOKEN, so no live plan either."); sys.exit(0)
        raise SystemExit("ROMM_API_TOKEN is not set")

    rep = json.load(open(f"{ROOT}/reports/{platform}_dryrun_v3.json"))
    state_path = f"{ROOT}/state/{platform}.json"
    state = json.load(open(state_path)) if os.path.exists(state_path) else {"collection_ids": {}, "members": {}}

    plan = build_plan(platform, rep, state, cfg)
    print(f"plan for {platform} (against live RomM membership):")
    print_plan(platform, plan)

    for t in plan:
        if t.get("skip"): continue
        if shrink_violation(len(t["actual"]), len(t["want"])) and not allow_shrink:
            raise SystemExit(f"SAFETY: '{t['name']}' would shrink {len(t['actual'])} -> {len(t['want'])} "
                             f"(> {int(MAX_SHRINK*100)}%). Looks like a bad fetch/match; "
                             f"inspect reports/, then rerun with --allow-shrink if legitimate.")

    if not writing:
        print("SAFETY: not applying (dry_run and/or --apply missing). Plan above is read-only.")
        sys.exit(0)

    for t in plan:
        if t.get("skip"):
            continue
        tier, name, cid = t["tier"], t["name"], t["cid"]
        if cid is None:
            c = romm("POST", "/api/collections", form={"name": name,
                  "description": "auto-generated by romm-playability; source-based verdicts, "
                                 "hardware/emulator dependent"},
                  params={"is_public": "true"})
            cid = c["id"]
            if cid in cfg["existing_collection_ids"]:
                raise SystemExit(f"SAFETY: created id {cid} collides with frozen list; aborting")
            state["collection_ids"][tier] = cid
            state["members"][tier] = []
            save_state(state_path, state)   # persist immediately: never orphan a collection
            print(f"created virtual collection '{name}' id={cid} (public)")
        for i in range(0, len(t["add"]), 200):
            romm("POST", f"/api/collections/{cid}/roms", body={"rom_ids": t["add"][i:i+200]})
        for i in range(0, len(t["remove"]), 200):
            romm("DELETE", f"/api/collections/{cid}/roms", body={"rom_ids": t["remove"][i:i+200]})
        # verify against RomM rather than assuming the writes landed
        live = get_collection(cid)
        got = set((live or {}).get("rom_ids") or [])
        if got != t["want"]:
            print(f"WARNING {name}: RomM holds {len(got)} after sync, expected {len(t['want'])} "
                  f"({len(t['want'] - got)} missing, {len(got - t['want'])} extra)")
        state["members"][tier] = sorted(got)
        save_state(state_path, state)
        print(f"{name}: members {len(got)} (+{len(t['add'])} / -{len(t['remove'])})")
    save_state(state_path, state)
    print("state ->", state_path)

if __name__ == "__main__":
    main()
