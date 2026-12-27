#!/usr/bin/env python3
"""Yuzu (Switch) compat source: archived official compatibility list.

The yuzu service shut down; the official JSON shipped with the last releases
survives in the flathub packaging repo. Each entry: title + compatibility
rating + release title-ids (16-hex, same format as RomM title_id).

Rating enum (yuzu CompatibilityStates):
  0 Perfect | 1 Great | 2 Okay | 3 Bad | 4 Unplayable | 5 Crashes | 99 Not-tested
Verified against known titles (MK8D=2/Okay, ARMS=0/Perfect, BotW=1/Great).

Output: cache/yuzu_compat.json
"""
import json, os, urllib.request, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

URL = "https://raw.githubusercontent.com/flathub/org.yuzu_emu.yuzu/master/compatibility_list.json"

SOURCE = "yuzu_compat"
MIN_RATED = 2000  # about 60% of the Dec 2026 count; see common.write_source
RAW = f"{ROOT}/cache/yuzu_compat.json"
# yuzu CompatibilityStates: 0 Perfect,1 Great,2 Okay,3 Bad,4 Unplayable,5 Crashes,99 Not tested
# "Okay" = major graphical/audio glitches but playable start to finish -> Playable
# (owner decision 2026-12-26: completable-with-issues lands in Playable).
# "Bad" = can't progress in some areas -> Partial.
TIER_MAP = {0: "playable", 1: "playable", 2: "playable", 3: "partial",
            4: "broken", 5: "broken", 99: "untested"}

def normalize(raw):
    return [common.entry([e.get("title")], e.get("compatibility"),
                         TIER_MAP.get(e.get("compatibility"), "untested"),
                         ids=[r.get("id") for r in (e.get("releases") or [])])
            for e in raw if e.get("title") or e.get("releases")]

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW)), minimum=MIN_RATED); return
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with NOPROXY.open(req, timeout=60) as r:
        data = json.load(r)
    out = f"{ROOT}/cache/yuzu_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    common.save_raw(out, data)
    common.write_source(SOURCE, normalize(data), minimum=MIN_RATED)
    from collections import Counter
    print(f"yuzu: {len(data)} entries -> {out}")
    print("rating distribution:", dict(Counter(e.get("compatibility") for e in data)))

if __name__ == "__main__":
    main()
