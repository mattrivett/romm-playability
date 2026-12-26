#!/usr/bin/env python3
"""Shared: platform -> RomM platform id, from config.local.yaml (falls back to config.yaml)."""
import os, re

ROOT = os.path.dirname(os.path.abspath(__file__))

def platform_ids():
    path = f"{ROOT}/config.local.yaml" if os.path.exists(f"{ROOT}/config.local.yaml") else f"{ROOT}/config.yaml"
    txt = open(path).read()
    out = {}
    # simple line-state parse: "  <name>:" at 2-space indent inside platforms block,
    # then the following "    romm_platform_id: N"
    in_plat = False
    cur = None
    for line in txt.splitlines():
        if re.match(r"^platforms:\s*$", line):
            in_plat = True; continue
        if in_plat and re.match(r"^\S", line):
            break
        if not in_plat:
            continue
        m = re.match(r"^  ([A-Za-z0-9_]+):\s*(#.*)?$", line)
        if m:
            cur = m.group(1); continue
        m2 = re.match(r"^    romm_platform_id:\s*(\d+)", line)
        if m2 and cur:
            out[cur] = int(m2.group(1)); cur = None
    return out

def platform_id(name):
    ids = platform_ids()
    if name not in ids:
        raise SystemExit(f"platform '{name}' has no romm_platform_id in config; add it under platforms:")
    return ids[name]


def base_url():
    """RomM base URL: config.local.yaml -> ROMM_BASE_URL env -> example placeholder."""
    path = f"{ROOT}/config.local.yaml"
    if os.path.exists(path):
        m = re.search(r'^\s*base_url:\s*"([^"]+)"', open(path).read(), re.M)
        if m: return m.group(1)
    return os.environ.get("ROMM_BASE_URL") or "https://romm.example.com"
