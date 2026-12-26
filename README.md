# romm-playability

Cross-reference a [RomM](https://github.com/rommapp/romm) library against emulator
compatibility data, then organize it into per-platform **Playable / Partial /
Not Playable** collections. Verdicts come from the reference emulators'
community compatibility data (PCSX2, RPCS3, ...) — "theoretically playable",
not "guaranteed on your hardware/emulator".

## How it works

```
fetch source compat data (cache/)  ->  fetch rom list from RomM (cache/)
        -> match (crc / serial / title) -> normalized tier
        -> report (reports/) -> [opt-in] apply tags + smart collections to RomM
```

1. **Fetch** — one adapter per source. Data snapshots land in `cache/` with the
   fetch timestamp.
2. **Match** — roms joined to source entries: CRC first (when available),
   serial for disc-based platforms, then normalized-title exact/fuzzy.
   Below the auto threshold but near = *review list*, never guessed.
3. **Normalize** — every source's tiers map onto one internal scale
   (configurable per platform):
   `playable | playable-issues | partial | broken | untested`.
   Roms with no source verdict are *untested* and deliberately stay out of
   the Not-Playable bucket — absence means "unknown", not "bad".
4. **Report** — per-rom verdicts with match-method provenance + summary
   counts. Dry run is the default and the safe state.
5. **Apply** (explicit opt-in only) — tag matched roms (`compat-<tier>` tags),
   create **smart collections** per platform filtered by tag+platform so they
   self-heal when verdicts change.

## Safety — read this first

- **The tool never deletes roms.** There is no code path for it.
- **Existing collections are never modified or deleted.** Their ids are pinned
  in `config.yaml` under `safety.existing_collection_ids` and the write stage
  refuses to touch them.
- Writes to RomM happen **only** if *both* the `--apply` CLI flag is passed
  *and* `safety.dry_run: false` in `config.yaml`. Default: read-only.
- Only collections this tool created itself (tracked in `state/`) can be
  updated by later runs.
- Keep a current backup of your RomM database before first apply.

## Setup: dedicated user, permissions, API token

See [SETUP.md](SETUP.md) — create a least-privilege RomM user, lock permissions,
create a scoped API token, and wire the secret. Do this before Quick start.

## Quick start

```sh
# requirements: python3 stdlib only. RomM API token via env:
export ROMM_API_TOKEN=<your-api-key>

# 1. fetch rom list for a platform (platform ids from /api/platforms)
python3 fetch_romm.py ps2

# 2. (fetch the compat source snapshot — see fetchers/README or adapters)
python3 fetchers/pcsx2_site.py     # scrapes the pcsx2.net/compat JSON blob
python3 fetchers/rpcs3_api.py      # rpcs3.net/compatibility?api=v1&export

# 3. dry-run match + report
python3 match.py ps2
# -> reports/ps2_dryrun.json

# 4. only after reviewing: real writes (also needs dry_run:false in config)
python3 apply.py ps2 --apply
```

## Platforms & sources

| Platform | Source | Join key | Notes |
|---|---|---|---|
| PS2 | pcsx2.net embedded compat JSON | title | tested-WORKING list; absence ≠ broken |
| PS3 | rpcs3.net official API export | serial/title_id + title | graded tiers |
| Xbox 360 | xenia-manager community DB (GitHub raw) | 8-hex title id | Playable/Gameplay/Loads/Unplayable |
| Switch | archived official yuzu compat list (flathub mirror) | 16-hex title id | 99 = never tested → excluded from collections |
| Dreamcast | redream.io compatibility table | title | Playable/Starts/Broken |
| Xbox | xemu.app compat.json (discovered via site JS) | title (+8-hex id in url) | Perfect/Playable/Starts/Intro/Broken |
| Wii / GameCube | wiki.dolphin-emu.org API | title | behind Anubis proof-of-work bot wall; the fetcher solves it; one API call per title |

No usable machine-readable source found (Dec 2026): PSX (DuckStation hosts no public list), PSP (ppsspp.org compat page
removed), N64 (simple64 list gone), Vita, PS4.

## Pipeline (per platform)

```sh
python3 fetch_romm.py <platform>      # rom list -> cache/
python3 fetchers/<source>.py          # compat data -> cache/
python3 match3.py <platform>          # dry-run report -> reports/
python3 report.py <platform>          # human review CSVs -> reports/csv/
# review the CSVs; record verdicts in overrides/<platform>_review.tsv
python3 apply.py <platform> --apply   # create/sync public collections (needs dry_run: false)
```

`state/<platform>.json` tracks collection ids + membership; re-running apply
diffs and syncs only the changes. Untested games are intentionally in NO
collection.

## Layout

```
config.yaml          all tunables: platform map, tier maps, match thresholds,
                     safety guards (dry_run, never-touch collection ids)
fetch_romm.py        fetch + slim rom list per platform -> cache/roms_<p>.json
fetchers/            one adapter per compat source (pcsx2_site, rpcs3_api, ...)
match.py             offline matcher: cache sources x cache roms -> reports/
apply.py             opt-in write stage: tags + smart collections (state-tracked)
cache/               raw data snapshots (git-ignored)
reports/             dry-run output, per-rom verdicts + provenance (git-ignored)
state/               last-applied verdicts per platform (for deltas/idempotency)
overrides/<p>.tsv    manual verdicts: rom_id<TAB>tier<TAB>note  (always win)
mapping/<p>.tsv      reviewed rom<->source-entry pairings (audit trail)
```

## What the sources actually tell you (known caveats)

- **PCSX2**: the `pcsx2.net/compat` dataset is effectively a *tested-working*
  list (~98% Playable). Absence from it is not evidence a game fails. Use it
  to fill the Playable bucket; don't derive Not-Playable from it.
- **RPCS3**: full graded status (Playable/Ingame/Intro/Nothing) via JSON
  export — supports the three-bucket split properly.
- Compatibility verdicts track desktop emulators. Browser-streaming stacks
  (EmulatorJS/Retropay...) lag behind; a listed-playable game can still run
  poorly through streaming.
- PS2 No-Intro filenames carry no disc serial; the wiki CRC is the *executable*
  CRC, so PS2 matching is title-based and needs a year-token guard
  (`Backyard Baseball '10` vs `...2009`).

## Scheduling

Run the fetchers + matcher on whatever cadence suits (monthly for fast-movers
like PS2/PS3). The pipeline is deterministic; only the fetch stage needs an
agent/human when a source changes format.
