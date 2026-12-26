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
