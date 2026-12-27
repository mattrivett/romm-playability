#!/usr/bin/env python3
"""ci/make_fixture.py — synthetic rom caches for the CI canary.

Writes cache/roms_<platform>.json for every platform in config.yaml with one
well-known game each; ci/check_fixture.py then requires a verdict for it. Proves the fetch->match pipeline runs end-to-end against
whatever the sources currently serve, without any RomM access.
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# a game every source has rated; titles as RomM would name them
KNOWN = {"ps2": "Okami", "ps3": "Demon's Souls", "xbox360": "Halo 3", "switch": "ARMS",
         "dreamcast": "Crazy Taxi", "psvita": "Persona 4 Golden", "xbox": "Halo: Combat Evolved",
         "wii": "Mario Kart Wii", "ngc": "Super Mario Sunshine"}


def platforms():
    txt = open(f"{ROOT}/config.yaml").read()
    block = txt.split("platforms:", 1)[1]
    out = []
    for line in block.splitlines():
        m = re.match(r"  (\w+):\s*$", line)
        if m:
            out.append(m.group(1))
    return out


def main():
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    for p in platforms():
        title = KNOWN[p]   # KeyError = new platform: add a known game above
        json.dump(
            [{"id": 1, "name": title, "fs_name": f"{title} (USA).iso",
              "fs_name_no_ext": f"{title} (USA)", "title_id": None, "crc": ""}],
            open(f"{ROOT}/cache/roms_{p}.json", "w"))
    print(f"fixtures for {len(platforms())} platforms")


if __name__ == "__main__":
    main()
