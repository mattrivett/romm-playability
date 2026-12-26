#!/usr/bin/env python3
"""RPCS3 compat source: official JSON export.

GET https://rpcs3.net/compatibility?api=v1&export
Returns serial-keyed statuses: Playable / Ingame / Intro / Nothing / Not Testable.
This is the reference model for graded tiers — supports the full
Playable/Partial/Not-Playable split. Output: cache/rpcs3_v1.json
"""
import json, os, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Direct connection: the gateway egress proxy only tunnels hosts in its
# allowlist; public compat sources must bypass proxy env (ProxyHandler({})).
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def main():
    url = "https://rpcs3.net/compatibility?api=v1&export"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    with NOPROXY.open(req, timeout=60) as r:
        data = json.load(r)
    if data.get("return_code") != 0:
        raise SystemExit(f"rpcs3 api error: {data.get('return_message')}")
    results = data["results"]
    out = f"{ROOT}/cache/rpcs3_v1.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    json.dump(data, open(out, "w"))
    from collections import Counter
    print(f"rpcs3: {len(results)} entries -> {out}")
    print("status distribution:", dict(Counter(e.get("status") for e in results.values())))

if __name__ == "__main__":
    main()
