#!/usr/bin/env python3
"""Stage 1: fetch RomM roms for a platform -> cache/roms_<platform>.json (resumable)."""
import json
import os, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
import plat_config
BASE = plat_config.base_url()
TOKEN = os.environ.get("ROMM_API_TOKEN", "")
KEEP = {"id", "name", "fs_name", "fs_name_no_ext", "fs_name_no_tags", "files"}

def romm_get(path, params=None):
    url = BASE + path
    if params: url += "?" + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOKEN}",
                                                       "User-Agent": "openclaw-playability-pipeline/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:
            print(f"  retry {attempt+1}: {e}", flush=True); time.sleep(3)
    raise SystemExit("romm fetch failed: " + url)

def alt_names(r):
    """Alternative titles RomM learned from its metadata providers (deduped, capped)."""
    names = list(r.get("alternative_names") or [])
    for meta in ("ss_metadata", "igdb_metadata", "launchbox_metadata"):
        names += list((r.get(meta) or {}).get("alternative_names") or [])
    seen, out = set(), []
    for n in names:
        n = (n or "").strip()
        if n and n.lower() not in seen and n != r.get("name"):
            seen.add(n.lower()); out.append(n)
    return out[:12]

def slim(r):
    return {"id": r["id"], "name": r.get("name"), "fs_name": r.get("fs_name"),
            "fs_name_no_ext": r.get("fs_name_no_ext"), "fs_name_no_tags": r.get("fs_name_no_tags"),
            "title_id": r.get("title_id"), "md5": r.get("md5_hash"), "sha1": r.get("sha1_hash"),
            "crc": r.get("crc_hash"), "alt_names": alt_names(r),
            "regions": r.get("regions") or [], "revision": r.get("revision"),
            "files": [f.get("name") for f in (r.get("files") or [])][:5]}

def fetch(platform, platform_id):
    """Download a platform's rom list to cache/roms_<platform>.json."""
    out = f"{ROOT}/cache/roms_{platform}.json"
    roms, offset = [], 0
    while True:
        d = romm_get("/api/roms", {"platform_ids": platform_id, "limit": 200, "offset": offset})
        items = d.get("items", [])
        roms.extend(slim(r) for r in items)
        total = d.get("total", 0)
        print(f"  {len(roms)}/{total}", flush=True)
        if not items or len(roms) >= total: break
        offset += 200
    os.makedirs(os.path.dirname(out), exist_ok=True)

    tmp = out + ".tmp"
    with open(tmp, "w") as f:
        json.dump(roms, f)
    os.replace(tmp, out)   # never leave a half-written rom list behind
    print(f"saved {len(roms)} roms -> {out}")

def main():
    if not TOKEN: raise SystemExit("ROMM_API_TOKEN is not set")
    platform = sys.argv[1]
    fetch(platform, plat_config.platform_id(platform))

if __name__ == "__main__":
    main()
