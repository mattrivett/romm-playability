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
        -> report (reports/) -> [opt-in] sync public collections in RomM
```

1. **Fetch** — one adapter per source. Data snapshots land in `cache/` with the
   fetch timestamp.
2. **Match** — roms joined to source entries: CRC first (when available),
   serial for disc-based platforms, then normalized-title exact/fuzzy.
   Below the auto threshold but near = *review list*, never guessed.
3. **Normalize** — every source's tiers map onto one internal scale
   (configurable per platform):
   `playable | partial | broken | untested`.
   Roms with no source verdict are *untested* and deliberately stay out of
   the Not-Playable bucket — absence means "unknown", not "bad".
4. **Report** — per-rom verdicts with match-method provenance + summary
   counts. Dry run is the default and the safe state.
5. **Apply** (explicit opt-in only) — tag matched roms (`compat-<tier>` tags),
   create **public virtual collections** per platform tier
   ("PS2 - Playable", "PS2 - Partial", "PS2 - Not Playable") and sync their
   membership via `POST/DELETE /api/collections/{id}/roms`, diffed against
   `state/<platform>.json`. Re-runs only add/remove what changed.
   (Not smart-collection *filters* or rom tags: RomM derives rom tags from
   file metadata and they are not writable, and a filter language can't
   express human override verdicts.)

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

# 2. fetch the compat source snapshot (one adapter per platform; see table below)
python3 fetchers/pcsx2_site.py     # scrapes the pcsx2.net/compat JSON blob

# 3. dry-run match + human review CSVs (writes nothing to RomM)
python3 match3.py ps2              # -> reports/ps2_dryrun_v3.json
python3 report.py ps2              # -> reports/csv/ps2_*.csv

# 4. only after reviewing: real writes (also needs dry_run: false in config)
python3 apply.py ps2 --apply       # create/sync public virtual collections
```

## Checking RomM's titles

RomM's metadata match sometimes picks another game, so a file gets the wrong title and artwork.

```sh
python3 audit_names.py                 # the platforms this tool manages, from the cached rom lists
python3 audit_names.py --fetch         # download the lists again first, e.g. after fixing titles
python3 audit_names.py --fetch psx     # any RomM platform
python3 audit_names.py --all           # every RomM platform
```

It only reads from RomM and writes `reports/csv/NAME_AUDIT.csv` (`NAME_AUDIT_psx.csv` when you name a
platform): one row per suspicious title with the
title the file name suggests and a link to the game in RomM. Rows are sorted by `level`:

| Level | Meaning |
|---|---|
| `wrong` | broken text, another number in the series, or a title that belongs to another file |
| `language` | the title is in another language than the file name |
| `vague` | only the start of the file's title |
| `check` | the words differ: a wrong match, or the same game's name in another region |
| `demo` | magazine, demo and kiosk discs |
| `minor` | probably fine: special editions, a brand left out, Japanese titles of fan translations |

### Correcting titles

`fix_names.py` changes titles in RomM from a list you approved, and nothing else about the game or file.

```sh
python3 fix_names.py --propose    # suggestions -> reports/csv/TITLE_FIXES.csv; put yes in "approve"
python3 fix_names.py --accept     # approved rows -> overrides/titles.tsv
python3 fix_names.py              # show what would change
python3 fix_names.py --apply      # change it (also needs dry_run: false)
```

RomM can't lock titles. A Complete rescan replaces them, and Update, Unmatched and Hashes scans can too,
so run the last command again after such a scan.

### Finding wrong matches and missing covers

`find_matches.py` lists games that carry another game's metadata match, or have no cover, with the
ScreenScraper, LaunchBox and SteamGridDB records whose name equals the file's title. It only reads from RomM.

```sh
python3 find_matches.py --count            # how many, for the platforms this tool manages
python3 find_matches.py --no-covers ps2    # wrong matches only
python3 find_matches.py wii                # -> reports/csv/MATCH_FIXES_wii.csv
python3 find_matches.py --discs xbox       # magazine and demo discs too (left out by default)
```

Lookups take a few seconds per game and are remembered in `cache/match_search.json`; delete it to search again.
The `cover_region` column is the region of the ScreenScraper cover, which is preferred. LaunchBox does not say, so
its covers show `?`: open `cover_link` to check, because they can come from any region.

To fix some of them, put `yes` in the `approve` column of `reports/csv/MATCH_FIXES.csv`, then:

```sh
python3 fix_matches.py                      # show what would change
python3 fix_matches.py --only "mario" --apply   # one game first (also needs dry_run: false)
python3 fix_matches.py --apply              # the rest; --list FILE reads another list
```

Titles stay as they are. RomM fetches the new summary, cover and screenshots, which replace the old ones. Each
game's old record is saved in `state/match_backups/`, and the run stops if anything else changes. A Complete or
Unmatched scan looks games up again and can bring a wrong match back.

## Platforms & sources

| Platform | Source | Join key | Notes |
|---|---|---|---|
| PS2 | pcsx2.net embedded compat JSON | title | tested-WORKING list; absence ≠ broken |
| PS3 | rpcs3.net official API export | serial/title_id + title | graded tiers |
| Xbox 360 | xenia-manager community DB (GitHub raw) | 8-hex title id | Playable/Gameplay/Loads/Unplayable |
| Switch | archived official yuzu compat list (flathub mirror) | 16-hex title id | 99 = never tested → excluded from collections |
| Dreamcast | redream.io compatibility table | title | Playable/Starts/Broken |
| Xbox | xemu.app compat.json (discovered via site JS) | title (+8-hex id in url) | Perfect/Playable/Starts/Intro/Broken |
| PS Vita | Vita3K/compatibility GitHub issues | title + PCSx title id | one open issue per game; exactly one state label: Playable / Ingame± / Intro / Bootable |
| Wii / GameCube | wiki.dolphin-emu.org rating categories | title | behind Anubis proof-of-work bot wall; the fetcher solves it; star rating 5=Perfect..1=Broken; ~25 requests for the full list, plus one per game it doesn't match (cached) |

No usable machine-readable source found as of Dec 2026 (verified dead upstream,
not just un-scrapable): PSX (DuckStation hosts no public list), PSP (ppsspp.org
compat section removed), N64 (simple64 list gone, project64.org DB offline),
3DS/DS (citra org dissolved), PS4 (no per-game ratings published).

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
reads the live membership from RomM first, syncs only the changes, and
verifies the result. If `state/` is lost, apply stops rather than create
duplicates; `--adopt` takes back collections this tool made. Run without --apply to see that plan read-only. Untested games are intentionally in NO
collection.

## Layout

```
config.yaml          sample config: platform -> RomM id + source adapter, thresholds,
                     safety guards (dry_run, never-touch collection ids)
config.local.yaml    your real values (git-ignored)
plat_config.py       platform slug -> RomM platform id, from the config
fetch_romm.py        fetch + slim rom list per platform -> cache/roms_<p>.json
fetchers/            one adapter per compat source (pcsx2_site, rpcs3_api,
                     xenia_canary, yuzu_compat, redream_compat, vita3k_issues,
                     xemu_site, dolphin_wiki). Each writes the normalized
                     cache/source_<name>.json (fetchers/common.py) and takes
                     --from-cache to rebuild it offline from the raw download
match3.py            offline matcher: cache sources x cache roms ->
                     reports/<p>_dryrun_v3.json (never touches RomM)
report.py            renders human review CSVs -> reports/csv/
apply.py             opt-in write stage: public virtual collections per tier,
                     membership diffed against LIVE RomM collections (never
                     deletes roms). Without --apply it prints a read-only plan
scripts/refresh.sh   full pipeline for every platform in state/
cache/               raw data snapshots (git-ignored)
reports/             dry-run reports + review CSVs (git-ignored)
state/<p>.json       collection ids + last-applied membership (idempotency)
overrides/<p>_review.tsv   human verdict ledger (always wins over sources):
                     header: action<TAB>key<TAB>src_title<TAB>note
                     force<TAB>file:<fs_name><TAB>source_title | block<TAB>file:<fs_name>
                     (keys: file:, sha1:, md5:, crc:; stale keys are reported)
overrides.py         loads/resolves the ledger
scripts/migrate_overrides.py   one-shot conversion from the old rom_id format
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

`scripts/refresh.sh` re-runs the whole pipeline for every platform that has a
`state/` file. Schedule it however you like — no daemon required:

```cron
# crontab -e   (monthly, 09:00 UTC)
0 9 1 * *  cd /path/to/romm-playability && sh scripts/refresh.sh >> refresh.log 2>&1
```

or a systemd timer. The fetchers write incremental `cache/` files, and
`apply.py` diffs membership, so re-runs are cheap and safe. The pipeline is
deterministic end-to-end; one platform failing does
not stop the others (failures are listed at the end and the exit code is 1).
A human only needs to intervene when a source
changes format (MAINTAINER knowledge lives in AGENTS.md).


## Reviewing matches in the browser

    python3 review_ui.py            # then open http://127.0.0.1:8765

Pick a platform to see the matcher's review list (near-misses) and unmatched
games. For each one: **accept** the suggestion, **search** the source list and
**use** a different title, or **block** it. Decisions are appended to
overrides/<platform>_review.tsv (keyed on the file name); press **Re-run
matcher** to see the effect. It never talks to RomM. Default bind is
127.0.0.1; --host 0.0.0.0 exposes it to your LAN with no auth.

The ledger is append-only: when a game has several decisions, the last one
wins, so changing your mind is just another click.
