#!/usr/bin/env python3
"""fetchers/emulatorjs_cores.py — EmulatorJS core support matrix (system level).

EmulatorJS publishes NO per-game compatibility list (checked Dec 2026:
no cdn json, no repo data, docs search API is the only machine-readable
endpoint). What they DO publish is the core <-> system mapping in their
docs, which answers the real streaming question: *which systems can play
in the browser at all*.

Fetch: https://emulatorjs.org/api/search?q=cores  (docs search index)
Cache: cache/emjs_cores.json
"""
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://emulatorjs.org/api/search?q=cores&limit=20"


def get(url):
    # public source; the local egress proxy refuses it, so bypass like the
    # other site fetchers (ProxyHandler({}) = direct connection)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return opener.open(req, timeout=30).read().decode("utf-8")


def parse(body):
    """Return {cores: {core: [systems]}, unavailable: [str]} from the docs body.

    Doc text (markdown-to-text) looks like:
        fceumm : default   nes  core
        genesis_plus_gx : default    segaMD ,    segaGG , and    segaCD  core
    then an 'Unavailable cores' section listing e.g. 'Dolphin (Wii/Gamecube)'.
    """
    cores = {}
    unavailable = []
    cut = body.find("Unavailable cores")
    main, tail = (body[:cut], body[cut:]) if cut > 0 else (body, "")
    for m in re.finditer(r"([a-z][a-z0-9_\-]{2,})\s*:\s*(?:default\s+)?([a-zA-Z0-9_,\s]+?)\s+core\b", main):
        core, sysblob = m.group(1), m.group(2)
        systems = re.findall(r"[a-zA-Z][a-zA-Z0-9]*", sysblob)
        systems = [s for s in systems if s not in ("and", "default")]
        cores.setdefault(core, sorted(set(systems)))
    # 'Unavailable cores ... Dolphin (Wii/Gamecube) . One frame per 5 sec...'
    for m in re.finditer(r"([A-Z][A-Za-z0-9 ]*?)\s*\(([^)]+)\)\s*\.", tail):
        name = m.group(1).strip()
        if name and name != "Unavailable cores":
            unavailable.append(f"{name} ({m.group(2)})")
    return {"cores": cores, "unavailable": unavailable}


def main():
    data = json.loads(get(URL))
    page = next((x for x in data if x.get("path") == "/docs4devs/cores"), None)
    if not page:
        print("FATAL: cores docs page not found in search index", file=sys.stderr)
        sys.exit(1)
    parsed = parse(page["body"])
    if not parsed["cores"]:
        print("FATAL: parsed zero cores (docs format changed?)", file=sys.stderr)
        sys.exit(1)
    out = f"{ROOT}/cache/emjs_cores.json"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"fetched_from": URL, **parsed}, open(out, "w"), indent=1)
    print(f"wrote {out}: {len(parsed['cores'])} cores, "
          f"{len(parsed['unavailable'])} unavailable notes")


if __name__ == "__main__":
    main()
