#!/usr/bin/env python3
"""stream_report.py — browser-streaming feasibility per platform (report only).

Answers: for each platform in config.yaml, can EmulatorJS (the engine RomM
browser-play uses) emulate it at all — and how does that line up with our
compat tiers? EmulatorJS ships NO per-game matrix, so the honest granularity
here is per-system, annotated with the known performance caveat and, when
you expose them, your own Stream_Success/Stream_Fail collections as ground
truth.

Reads:  cache/emjs_cores.json (fetchers/emulatorjs_cores.py),
        cache/roms_<p>.json + reports/<p>_dryrun_v3.json when present
Writes: reports/csv/stream_matrix.csv  (config platforms, with tier stats)
        reports/csv/stream_library.csv (EVERY populated RomM platform)

No RomM writes.
"""
import csv
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

# EmulatorJS docs system slug -> our config platform key. Verified against
# their core list (docs4devs/cores) Dec 2026.
SYS_MAP = {
    "ps2": None,        # no ps2 entry in cores list -> see unavailable/unknown
    "ps3": None,
    "xbox": None,
    "xbox360": None,
    "switch": None,
    "dreamcast": None,  # yabause is segaSaturn only; no DC core published
    "psvita": None,
    "wii": None,        # explicitly listed unavailable (perf)
    "ngc": None,
}


def load_yaml_platforms():
    txt = open(f"{ROOT}/config.yaml").read()
    block = txt.split("platforms:", 1)[1]
    plats = {}
    cur = None
    for line in block.splitlines():
        m = re.match(r"  (\w+):\s*$", line)
        if m:
            cur = m.group(1)
            plats[cur] = {"platform_id": None}
        m2 = re.match(r"\s+platform_id:\s*(\d+)", line)
        if m2 and cur:
            plats[cur]["platform_id"] = int(m2.group(1))
    return plats


def classify(platform, cores, unavailable):
    """stream status: yes / no-explicit / unknown at SYSTEM level."""
    hits = [c for c, systems in cores.items() if platform in [s.lower() for s in systems]]
    for note in unavailable:
        if platform in note.lower():
            return "NO (listed unavailable)", note.strip()
    if hits:
        return "YES", ", ".join(sorted(hits))
    return "UNKNOWN (no core published)", ""


def main():
    plat_key = sys.argv[1] if len(sys.argv) > 1 else None
    plats = load_yaml_platforms()
    cores_path = f"{ROOT}/cache/emjs_cores.json"
    if not os.path.exists(cores_path):
        print("run fetchers/emulatorjs_cores.py first"); sys.exit(1)
    cj = json.load(open(cores_path))
    cores, unavailable = cj["cores"], cj["unavailable"]

    rows = []
    for key, pinfo in plats.items():
        if plat_key and key != plat_key:
            continue
        status, core = classify(key, cores, unavailable)
        # join with tier stats from latest dry-run
        stats = ""
        dr = f"{ROOT}/reports/{key}_dryrun_v3.json"
        if os.path.exists(dr):
            d = json.load(open(dr))
            t = d.get("tiers", {})
            stats = f"playable={t.get('playable',0)} partial={t.get('partial',0)} broken={t.get('broken',0)}"
        rows.append({"platform": key, "stream_status": status,
                     "core": core, "compat_tiers": stats,
                     "caveat": "system-level only: EmulatorJS publishes no per-game tests"})
    os.makedirs(f"{ROOT}/reports/csv", exist_ok=True)
    out = f"{ROOT}/reports/csv/stream_matrix.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    for r in rows:
        print(f"{r['platform']:9} {r['stream_status']:28} {r['core']:20} {r['compat_tiers']}")
    print(f"-> {out}")
    stream_report_library()


# ---- library-wide view: every RomM platform with roms, mapped to cores ----
NAME_MAP = [  # (regex on RomM platform name, core-system slugs in cores list)
    ("(?<!super )nintendo entertainment system", ["nes"]), ("super nintendo|super famicom", ["snes"]),
    ("game boy advance", ["gba"]), ("game boy color|game boy\b", ["gb"]),
    ("virtual boy", ["vb"]), ("nintendo ds\b|dsi", ["nds"]),
    ("3ds", ["3ds"]), ("nintendo 64\b", ["n64"]),
    ("playstation\b|playstation 1", ["psx"]), ("playstation portable|\bpsp\b", ["psp"]),
    ("saturn", ["segasaturn"]), ("mega drive|genesis", ["segamd"]),
    ("game gear", ["segagg"]), ("master system", ["segams"]), ("32x", ["sega32x"]),
    ("sega cd|mega cd", ["segacd"]), ("3do", ["3do"]),
    ("jaguar", ["jaguar"]), ("lynx", ["lynx"]),
    ("atari 2600", ["atari2600"]), ("atari 5200", ["a5200"]), ("atari 7800", ["atari7800"]),
    ("colecovision", ["coleco"]), ("c64|commodore 64", ["c64"]),
    ("amiga\b", ["amiga"]), ("pc engine|turbografx", ["pce"]),
    ("neo geo pocket", ["ngp"]), ("wonderSwan", ["ws"]),
    ("arcade|mame", ["arcade", "mame2003"]), ("^dos$|dosbox", ["dos"]),
]


def stream_report_library():
    import re
    cj = json.load(open(f"{ROOT}/cache/emjs_cores.json"))
    cores = cj["cores"]
    try:
        import urllib.request
        tok = os.environ.get("ROMM_API_TOKEN", "")
        base = os.environ.get("ROMM_BASE_URL", "")
        if not (base and tok):
            print("stream_library skipped: set ROMM_BASE_URL + ROMM_API_TOKEN"); return
        req = urllib.request.Request(base.rstrip("/") + "/api/platforms",
                                     headers={"Authorization": f"Bearer {tok}", "User-Agent": "Mozilla/5.0"})
        plats = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        print("stream_library skipped:", e); return
    ps = plats if isinstance(plats, list) else plats.get("items", plats.get("platforms", []))
    rows = []
    for p in ps:
        n = int(p.get("rom_count") or 0)
        if n == 0: continue
        name = p.get("name", "").lower()
        slugs = set()
        for pat, syslist in NAME_MAP:
            if re.search(pat, name):
                for s in syslist:
                    for c, systems in cores.items():
                        if s in [x.lower() for x in systems]:
                            slugs.add(c)
        status = "streamable" if slugs else "no core published"
        rows.append({"platform": p.get("name"), "roms": n, "status": status,
                     "cores": ", ".join(sorted(slugs))})
    rows.sort(key=lambda r: (-int(r["roms"]) if r["status"] == "streamable" else 0, -int(r["roms"])))
    out = f"{ROOT}/reports/csv/stream_library.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["platform", "roms", "status", "cores"])
        w.writeheader(); w.writerows(rows)
    print(f"-> {out}: {sum(1 for r in rows if r['status']=='streamable')}/{len(rows)} populated platforms streamable")

if __name__ == "__main__":
    main()


if __name__ == "__main__":
    main()


# ---- library-wide view: every RomM platform with roms, mapped to cores ----
NAME_MAP = [  # (regex on RomM platform name, core-system slugs in cores list)
    ("(?<!super )nintendo entertainment system", ["nes"]), ("super nintendo|super famicom", ["snes"]),
    ("game boy advance", ["gba"]), ("game boy color|game boy\b", ["gb"]),
    ("virtual boy", ["vb"]), ("nintendo ds\b|dsi", ["nds"]),
    ("3ds", ["3ds"]), ("nintendo 64\b", ["n64"]),
    ("playstation\b|playstation 1", ["psx"]), ("playstation portable|\bpsp\b", ["psp"]),
    ("saturn", ["segasaturn"]), ("mega drive|genesis", ["segamd"]),
    ("game gear", ["segagg"]), ("master system", ["segams"]), ("32x", ["sega32x"]),
    ("sega cd|mega cd", ["segacd"]), ("3do", ["3do"]),
    ("jaguar", ["jaguar"]), ("lynx", ["lynx"]),
    ("atari 2600", ["atari2600"]), ("atari 5200", ["a5200"]), ("atari 7800", ["atari7800"]),
    ("colecovision", ["coleco"]), ("c64|commodore 64", ["c64"]),
    ("amiga\b", ["amiga"]), ("pc engine|turbografx", ["pce"]),
    ("neo geo pocket", ["ngp"]), ("wonderSwan", ["ws"]),
    ("arcade|mame", ["arcade", "mame2003"]), ("^dos$|dosbox", ["dos"]),
]


def stream_report_library():
    import re
    cj = json.load(open(f"{ROOT}/cache/emjs_cores.json"))
    cores = cj["cores"]
    try:
        import urllib.request
        tok = os.environ.get("ROMM_API_TOKEN", "")
        base = os.environ.get("ROMM_BASE_URL", "")
        if not (base and tok):
            print("stream_library skipped: set ROMM_BASE_URL + ROMM_API_TOKEN"); return
        req = urllib.request.Request(base.rstrip("/") + "/api/platforms",
                                     headers={"Authorization": f"Bearer {tok}", "User-Agent": "Mozilla/5.0"})
        plats = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        print("stream_library skipped:", e); return
    ps = plats if isinstance(plats, list) else plats.get("items", plats.get("platforms", []))
    rows = []
    for p in ps:
        n = int(p.get("rom_count") or 0)
        if n == 0: continue
        name = p.get("name", "").lower()
        slugs = set()
        for pat, syslist in NAME_MAP:
            if re.search(pat, name):
                for s in syslist:
                    for c, systems in cores.items():
                        if s in [x.lower() for x in systems]:
                            slugs.add(c)
        status = "streamable" if slugs else "no core published"
        rows.append({"platform": p.get("name"), "roms": n, "status": status,
                     "cores": ", ".join(sorted(slugs))})
    rows.sort(key=lambda r: (-int(r["roms"]) if r["status"] == "streamable" else 0, -int(r["roms"])))
    out = f"{ROOT}/reports/csv/stream_library.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["platform", "roms", "status", "cores"])
        w.writeheader(); w.writerows(rows)
    print(f"-> {out}: {sum(1 for r in rows if r['status']=='streamable')}/{len(rows)} populated platforms streamable")
