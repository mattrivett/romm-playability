#!/usr/bin/env python3
"""Apply stage: tag roms + create smart collections in RomM. OPT-IN ONLY.

Refuses to run unless ALL hold:
  1. --apply flag passed
  2. config.yaml safety.dry_run == false
  3. collections it may touch are ONLY ones it created itself (tracked in state/)
  4. never touches: rom deletion (no code path), collection ids listed in
     safety.existing_collection_ids

Writes:
  - rom tags:  <tag_prefix><tier>  (e.g. compat-playable) via PUT /api/roms/<id>
  - smart collections per platform via POST /api/collections/smart with
    filter_criteria {"tags":[...],"platforms":[id],...}  -> membership self-heals

Read config.yaml; requires cache + reports present (run fetch + match first).
"""
import json, os, re, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("ROMM_BASE_URL") or "https://romm.example.com"
TOKEN = os.environ.get("ROMM_API_TOKEN", "")

def load_cfg():
    txt = open(f"{ROOT}/config.yaml").read()
    # minimal flat parse of the two keys we gate on
    m = re.search(r"dry_run:\s*(true|false)", txt)
    dry = (m.group(1) == "true") if m else True
    m2 = re.search(r"existing_collection_ids:\s*\[([^\]]*)\]", txt)
    frozen = [int(x) for x in re.findall(r"\d+", m2.group(1))] if m2 else []
    m3 = re.search(r'tag_prefix:\s*"?([^"\n#]+)"?', txt)
    prefix = m3.group(1).strip() if m3 else "compat-"
    return {"dry_run": dry, "existing_collection_ids": frozen, "tag_prefix": prefix}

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

    rep = json.load(open(f"{ROOT}/reports/{platform}_dryrun.json"))
    state_path = f"{ROOT}/state/{platform}.json"
    state = json.load(open(state_path)) if os.path.exists(state_path) else {"tagged": {}, "collection_ids": {}}

    platform_id = rep.get("platform_id") or {"ps2": 464, "ps3": 315}[platform]
    # 1) tag roms (idempotent: only re-tag when tier changed)
    changed = 0
    for r in rep["results"]:
        want = cfg["tag_prefix"] + r["tier"]
        if state["tagged"].get(str(r["rom_id"])) == want:
            continue
        rom = romm("GET", f"/api/roms/{r['rom_id']}")
        tags = list(rom.get("tags") or [])
        tags = [t for t in tags if not t.startswith(cfg["tag_prefix"])] + [want]
        romm("PUT", f"/api/roms/{r['rom_id']}", body={"tags": tags})
        state["tagged"][str(r["rom_id"])] = want
        changed += 1
    # 2) smart collections per tier (never touch frozen ids; only update ids in state)
    names = {"playable": f"{platform.upper()} — Playable", "partial": f"{platform.upper()} — Partial",
             "broken": f"{platform.upper()} — Not Playable"}
    for tier, name in names.items():
        cid = state["collection_ids"].get(tier)
        if cid is not None:
            if cid in cfg["existing_collection_ids"]:
                raise SystemExit(f"BUG/SAFETY: state collection {cid} is in frozen list; aborting")
            romm("PUT", f"/api/collections/smart/{cid}",
                 body={"name": name, "filter_criteria": json.dumps({"tags": [cfg["tag_prefix"] + tier], "platforms": [platform_id]})})
        else:
            c = romm("POST", "/api/collections/smart",
                     form={"name": name, "description": f"auto: {platform} {tier} (romm-playability, verdicts {rep['generated']})",
                           "filter_criteria": json.dumps({"tags": [cfg["tag_prefix"] + tier], "platforms": [platform_id]}),
                           "is_public": "true"})
            state["collection_ids"][tier] = c["id"]
            print(f"created smart collection {name} -> id {c['id']}")
    json.dump(state, open(state_path, "w"), indent=1)
    print(f"tagged/retagged {changed} roms; state -> {state_path}")

if __name__ == "__main__":
    main()
