"""Shared helpers for source adapters (fetchers/*.py).

Every adapter writes ONE normalized file the matcher reads:

  cache/source_<name>.json
  {
    "schema": 1,
    "source": "<name>",
    "fetched_at": "<ISO-8601 UTC>",
    "skipped": null | "<reason>",      # adapter ran but could not fetch (e.g. CI bot-wall)
    "count": N,
    "entries": [
      {"titles": ["Primary Title", "Alt Title", ...],   # first = display title
       "ids":    ["SLUS20547", "0100ABCD...", ...],     # normalized: upper, no dashes
       "status": "<raw source status>",
       "tier":   "playable" | "partial" | "broken" | "untested",
       "platforms": ["wii"],   # optional: entry only counts for these platforms
       ...optional extras (region, ...)}
    ]
  }

Adapters keep their raw download in cache/ too, and accept --from-cache to
rebuild source_<name>.json from that raw file without network access.
Status->tier mapping lives in each adapter (TIER_MAP), next to the status
vocabulary it knows. Adding an emulator = one new adapter file + a
`source:` line under the platform in config.yaml.
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = 1
TIERS = ("playable", "partial", "broken", "untested")


def norm_id(s):
    return (s or "").replace("-", "").strip().upper()


def entry(titles, status, tier, ids=(), **extra):
    titles = [t.strip() for t in (titles or []) if t and t.strip()]
    ids = [norm_id(i) for i in (ids or []) if i and norm_id(i)]
    e = {"titles": list(dict.fromkeys(titles)), "ids": list(dict.fromkeys(ids)),
         "status": status, "tier": tier}
    e.update({k: v for k, v in extra.items() if v is not None})
    return e


def source_path(name):
    return f"{ROOT}/cache/source_{name}.json"


def write_source(name, entries, skipped=None, minimum=1):
    """Validate + write cache/source_<name>.json.

    minimum = fewest RATED (tier != untested) entries that is plausible for this
    source. Fewer means the site changed format or its status vocabulary, so we
    abort and leave the previous good file alone. Ignored when skipped is set.
    """
    bad = [e for e in entries if e.get("tier") not in TIERS or not (e.get("titles") or e.get("ids"))]
    if bad:
        raise SystemExit(f"{name}: {len(bad)} malformed entries, e.g. {bad[0]!r}")
    rated = sum(e["tier"] != "untested" for e in entries)
    if not skipped and rated < minimum:
        raise SystemExit(f"{name}: only {rated} rated entries ({len(entries)} total), expected at least "
                         f"{minimum}; source format probably changed. Previous file kept.")
    doc = {"schema": SCHEMA, "source": name,
           "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "skipped": skipped, "count": len(entries), "entries": entries}
    path = source_path(name)
    save_raw(path, doc)
    from collections import Counter
    tiers = dict(Counter(e["tier"] for e in entries))
    print(f"{name}: {len(entries)} normalized entries -> {path} {tiers}"
          + (f" [SKIPPED: {skipped}]" if skipped else ""))
    return path


def from_cache_requested():
    return "--from-cache" in sys.argv


def load_raw(path):
    if not os.path.exists(path):
        raise SystemExit(f"--from-cache: raw cache {path} not found; run without --from-cache first")
    with open(path) as f:
        return json.load(f)


def save_raw(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)
