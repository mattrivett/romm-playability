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

def main():
    platform = sys.argv[1] if len(sys.argv) > 1 else "ps2"
    apply_flag = "--apply" in sys.argv
    cfg = load_cfg()
    print(f"safety: dry_run={cfg['dry_run']} apply_flag={apply_flag} frozen_collection_ids={cfg['existing_collection_ids']}")
    if cfg["dry_run"] or not apply_flag:
        print("SAFETY: not applying (dry_run and/or --apply missing). Use reports/ output to review first.")
        sys.exit(0)

    if not TOKEN:
        raise SystemExit("ROMM_API_TOKEN is not set")
    rep = json.load(open(f"{ROOT}/reports/{platform}_dryrun_v3.json"))
    state_path = f"{ROOT}/state/{platform}.json"
    state = json.load(open(state_path)) if os.path.exists(state_path) else {"collection_ids": {}, "members": {}}
    import plat_config; platform_id = plat_config.platform_id(platform)

    # membership per tier (playable/partial/broken only; untested intentionally absent)
    want = {"playable": set(), "partial": set(), "broken": set()}
    for r in rep["results"]:
        if r["tier"] in want: want[r["tier"]].add(r["rom_id"])

    # preflight: no tracked collection may be on the frozen list; no tier may collapse
    allow_shrink = "--allow-shrink" in sys.argv
    for tier, cid in state["collection_ids"].items():
        if cid in cfg["existing_collection_ids"]:
            raise SystemExit(f"SAFETY: state tracks frozen collection id {cid}; aborting")
    for tier in want:
        prev_n = len(state["members"].get(tier, []))
        if shrink_violation(prev_n, len(want[tier])) and not allow_shrink:
            raise SystemExit(f"SAFETY: tier '{tier}' would shrink {prev_n} -> {len(want[tier])} "
                             f"(> {int(MAX_SHRINK*100)}%). Looks like a bad fetch/match; "
                             f"inspect reports/, then rerun with --allow-shrink if legitimate.")

    names = {"playable": f"{platform.upper()} - Playable", "partial": f"{platform.upper()} - Partial",
             "broken": f"{platform.upper()} - Not Playable"}
    for tier, name in names.items():
        cid = state["collection_ids"].get(tier)
        if cid is None and tier == "broken" and platform in NO_BROKEN_COLLECTION:
            print(f"skip '{name}': {platform} source is a tested-working list; absence != broken")
            continue
        if cid is None:
            c = romm("POST", "/api/collections", form={"name": name,
                  "description": f"auto-generated by romm-playability; verdicts as of run; source-based, hardware/emulator dependent"},
                  params={"is_public": "true"})
            cid = c["id"]
            if cid in cfg["existing_collection_ids"]:
                raise SystemExit(f"SAFETY: created id {cid} collides with frozen list; aborting")
            state["collection_ids"][tier] = cid
            save_state(state_path, state)   # persist immediately: never orphan a collection
            print(f"created virtual collection '{name}' id={cid} (public)")
        cur = set(state["members"].get(tier, []))
        to_add = sorted(want[tier] - cur)
        to_del = sorted(cur - want[tier])
        for chunk_i in range(0, len(to_add), 200):
            romm("POST", f"/api/collections/{cid}/roms", body={"rom_ids": to_add[chunk_i:chunk_i+200]})
        for chunk_i in range(0, len(to_del), 200):
            romm("DELETE", f"/api/collections/{cid}/roms", body={"rom_ids": to_del[chunk_i:chunk_i+200]})
        state["members"][tier] = sorted(want[tier])
        save_state(state_path, state)
        print(f"{name}: members {len(want[tier])} (+{len(to_add)} / -{len(to_del)})")
    save_state(state_path, state)
    print("state ->", state_path)

if __name__ == "__main__":
    main()
