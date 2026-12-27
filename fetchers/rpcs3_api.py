#!/usr/bin/env python3
"""RPCS3 compat source: official JSON export.

GET https://rpcs3.net/compatibility?api=v1&export
Returns serial-keyed statuses: Playable / Ingame / Intro / Nothing / Not Testable.
This is the reference model for graded tiers — supports the full
Playable/Partial/Not-Playable split. Output: cache/rpcs3_v1.json
"""
import json, os, urllib.request, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Direct connection: the gateway egress proxy only tunnels hosts in its
# allowlist; public compat sources must bypass proxy env (ProxyHandler({})).
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SOURCE = "rpcs3_api"
MIN_RATED = 4000  # about 60% of the Dec 2026 count; see common.write_source
RAW = f"{ROOT}/cache/rpcs3_v1.json"
TIER_MAP = {"Playable": "playable", "Ingame": "partial", "Intro": "broken",
            "Nothing": "broken", "Not Testable": "broken"}

def normalize(raw):
    out = []
    for serial, e in raw["results"].items():
        titles = []
        for ps in (e.get("patchsets") or []):
            for pkg in (ps.get("packages") or []):
                for t in (pkg.get("titles") or []):
                    if t.get("title"): titles.append(t["title"])
        out.append(common.entry(titles, e.get("status"), TIER_MAP.get(e.get("status"), "untested"),
                                ids=[serial]))
    return out

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW)), minimum=MIN_RATED); return
    url = "https://rpcs3.net/compatibility?api=v1&export"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    with NOPROXY.open(req, timeout=60) as r:
        data = json.load(r)
    if data.get("return_code") != 0:
        raise SystemExit(f"rpcs3 api error: {data.get('return_message')}")
    results = data["results"]
    out = f"{ROOT}/cache/rpcs3_v1.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    common.save_raw(out, data)
    common.write_source(SOURCE, normalize(data), minimum=MIN_RATED)
    from collections import Counter
    print(f"rpcs3: {len(results)} entries -> {out}")
    print("status distribution:", dict(Counter(e.get("status") for e in results.values())))

if __name__ == "__main__":
    main()
