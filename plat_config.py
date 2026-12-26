#!/usr/bin/env python3
"""Shared config access: per-platform fields + RomM base URL.

Reads config.yaml, then overlays config.local.yaml (git-ignored) per field, so
the local file only needs the values that differ (e.g. romm_platform_id).
Minimal line parser: 2-space platform keys under top-level `platforms:`, with
4-space scalar fields beneath. Comments are ignored.
"""
import os, re

ROOT = os.path.dirname(os.path.abspath(__file__))


def _parse_platforms(path):
    out, in_plat, cur = {}, False, None
    if not os.path.exists(path):
        return out
    for raw in open(path).read().splitlines():
        line = re.sub(r"\s+#.*$", "", raw)
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.match(r"^platforms:\s*$", line):
            in_plat = True; continue
        if in_plat and re.match(r"^\S", line):
            in_plat = False; cur = None; continue
        if not in_plat:
            continue
        m = re.match(r"^  ([A-Za-z0-9_]+):\s*$", line)
        if m:
            cur = m.group(1); out.setdefault(cur, {}); continue
        m2 = re.match(r"^    ([A-Za-z0-9_]+):\s*(\S.*?)\s*$", line)
        if m2 and cur:
            v = m2.group(2).strip().strip('"').strip("'")
            out[cur][m2.group(1)] = int(v) if v.isdigit() else v
    return out


def platforms():
    """{platform: {field: value}} with config.local.yaml overlaid on config.yaml."""
    merged = _parse_platforms(f"{ROOT}/config.yaml")
    for p, fields in _parse_platforms(f"{ROOT}/config.local.yaml").items():
        merged.setdefault(p, {}).update(fields)
    return merged


def platform_ids():
    return {p: f["romm_platform_id"] for p, f in platforms().items() if "romm_platform_id" in f}


def platform_id(name):
    ids = platform_ids()
    if name not in ids:
        raise SystemExit(f"platform '{name}' has no romm_platform_id in config; add it under platforms:")
    return ids[name]


def source(name):
    """Source adapter name for a platform (fetchers/<source>.py -> cache/source_<source>.json)."""
    src = platforms().get(name, {}).get("source")
    if not src:
        raise SystemExit(f"platform '{name}' has no 'source:' in config.yaml")
    if not os.path.exists(f"{ROOT}/fetchers/{src}.py"):
        raise SystemExit(f"platform '{name}': source '{src}' has no fetchers/{src}.py")
    return src


def base_url():
    """RomM base URL: config.local.yaml -> ROMM_BASE_URL env -> example placeholder."""
    path = f"{ROOT}/config.local.yaml"
    if os.path.exists(path):
        m = re.search(r'^\s*base_url:\s*"([^"]+)"', open(path).read(), re.M)
        if m: return m.group(1)
    return os.environ.get("ROMM_BASE_URL") or "https://romm.example.com"


if __name__ == "__main__":
    import sys
    # shell helper:  python3 plat_config.py source ps2
    if len(sys.argv) == 3 and sys.argv[1] == "source":
        print(source(sys.argv[2]))
    else:
        import json; print(json.dumps(platforms(), indent=1))
