# AGENTS.md — notes for coding agents (and humans) working on this repo

These notes exist because the fetchers read other projects' sites and
databases, and those change format a few times a year. Everything here is
verified operational knowledge, not theory. The *tool itself* does not
require an agent — see README.md; this file is for whoever edits the code.

## Hard rules (library safety — do not violate)
- This tool operates on a LIVE RomM library. **Never delete roms, files, saves, or collections** — not via API, not "to clean up".
- Collections listed in `config.yaml → safety.existing_collection_ids` belong to the human and are read-only forever.
- Writes require BOTH `--apply` and `dry_run: false`. Never flip `dry_run` yourself; the human flips it.
- Only collections created by this tool (tracked in `state/<platform>.json → collection_ids`) may be updated by `apply.py`.
- Membership is explicit (POST/DELETE `/api/collections/{id}/roms`), not smart-collection filters: RomM derives rom "tags" from metadata and they are NOT writable, and smart filters can't express the tier logic + human overrides. `state/<platform>.json` is the source of truth for diffs.

## Network notes
- RomM: set `ROMM_BASE_URL` (or `romm.base_url` in config.local.yaml). Prefer HTTPS.
- Fetchers connect **directly** to public data sources (pcsx2.net, rpcs3.net, raw.githubusercontent.com, redream.io, xemu.app...) — they build their own opener with `ProxyHandler({})`. If your network *requires* a proxy for outbound access, patch the `NOPROXY` openers in `fetchers/*` to honor env instead. curl equivalent when probing by hand: plain `curl` (no `--noproxy`).
- wiki.pcsx2.net is Cloudflare-protected; do not hammer it. Use the JSON embedded in pcsx2.net/compat instead (fetchers/pcsx2_site.py discovers it from webpack chunks; if it breaks, the site re-hashed its bundles).

## RomM API gotchas (verified against RomM 5.5.2)
- `/api/roms` filter param is **`platform_ids`** (plural). `platform_id` is silently ignored → returns the entire library (~140k roms). `with_total=true` to count. `limit` max 1000; slim fields via `with_files=false` if possible.
- User agent must look like a real client; bare `Python-urllib` gets 403 from some paths.
- Collections: POST /api/collections (virtual, multipart form; `is_public` is a QUERY param, not a form field — form field silently creates a private collection), POST /api/collections/smart (form with `filter_criteria` = JSON **string**), roms: PUT /api/roms/<id> with `{"tags":[...]}` replaces tags — always GET-merge-PUT, never clobber existing tags.
- Token scopes: check with `/api/users/me` (`oauth_scopes`) before assuming write access.

## Multi-platform additions (2026-12-26)
- Sources: xenia-manager/database (xbox360; MERGE stable+canary, canary wins), flathub mirror of archived yuzu compatibility_list.json (switch; enum 0 Perfect,1 Great,2 Okay,3 Bad,4 Unplayable,5 Crashes,99 not-tested — verified vs known titles), redream.io HTML table (dreamcast), Vita3K/compatibility GitHub issues (psvita; issue title ends `[PCSG00783]` = RomM title_id; one *Status label* per issue: Playable / Ingame + / Ingame - / Intro / Bootable), wiki.dolphin-emu.org (wii/ngc).
- Dolphin wiki is behind **Anubis** PoW: embedded `anubis_challenge` JSON → sha256(randomData+nonce) with `difficulty` leading ZERO HEX DIGITS (not bits) → `/.within.website/x/cmd/anubis/api/pass-challenge?id=&response=<hex>&nonce=&elapsedTime=<ms>`; wait ≥3s before submit or get 403. Cookie lasts ~7 days. API action endpoints are gone; page through `Category:N stars (Rating)` (5=Perfect…1=Broken, 0=unrated) for all titles in ~25 requests. Names the list doesn't match are looked up once for redirects (cache/dolphin_aliases.json). "(GC)"/"(Wii)" page tags become `platforms` on the entry, which match3 honours.
- Vita3K via GitHub issues needs a token for volume (anonymous 60 req/h caps ~35 pages); `gh auth token` fallback built in.
- Dead ends (verified dead/moved Dec 2026; re-check ~Q1 2027 before chasing again): melonds.com, data.duckstation.org, compat.xemu.app, api.sudachi-emu.org (DNS dead), ppsspp.org/compat (section removed entirely), simple64.github.io list, project64 wiki, api.citra-emu.org, wiki SOLR sosw.dolphin-emu.org (403), redump.org, web.archive.org (persistent 503). Platforms with no surviving dataset: PSX, PSP, N64, 3DS/DS, PS4.
- Platform ids for THIS instance live in config.local.yaml `platforms:` (plat_config.py). Sample has EXAMPLE values.
- report.py renders the review CSVs (utf-8-sig, Excel-safe). Set `REPORTS_DIR` (env) to have scripts/refresh.sh copy them wherever reviewers actually look.

## Matching notes
- PS2 No-Intro filenames have no disc serial/CRC tokens; the wiki `crc` field is the executable CRC. PS2 matching is title-based: strip region/rev parentheticals, guard year tokens (Backyard Baseball '10 ≠ ...2009), fuzzy ≥0.92 auto, 0.80–0.92 → review list only.
- Unicode trap: NFKD decomposes `™` into the LETTERS "TM" — strip ™®© etc. BEFORE normalizing, or "bowlingtm" never matches "bowling".
- Symbol strip + roman-numeral folding + 2-digit-year expansion live in norm_title(); change it and all platform match rates move together.
- PS3: serial regex `[A-Z]{4}\d{5}` in filename works well; RPCS3 export is serial-keyed.
- xbox360/switch/psvita join on RomM `title_id` (8-hex xbox / 16-hex switch / PCSx##### vita); when title_id is missing, filename serial regexes recover ~15% more.
- PCSX2 dataset is a *tested-working* list; absence ≠ broken. Don't create a Not-Playable collection from PCSX2 alone.

## Conventions
- Python 3.9+, **stdlib only** — no venv, no pip, works in minimal containers and on a NAS.
- Everything fetched goes under `cache/` (git-ignored) with fetch time recorded.
- Reports in `reports/`, applied state in `state/`, human-auditable TSVs in `mapping/` and `overrides/` (overrides always win over source verdicts).
- overrides/<platform>_review.tsv is the human verdict ledger (header line required):
  force<TAB>file:<fs_name><TAB>source_title pins a match; block<TAB>file:<fs_name> vetoes one forever.
  Keys may also be sha1:/md5:/crc:; never key new rows on rom_id (renumbers on rescan).
  Append with a provenance comment; never rewrite history rows.

## Safety guards added in review (2026-12-26)
- apply.py aborts if a tier would shrink >30% (tiers with >=20 members); override with --allow-shrink after inspecting reports/. State is saved after every collection create/sync (atomic).
- config gate parsing ignores comments, anchors at line start, fails safe to dry-run. Token required.
- ps2 never gets a "Not Playable" collection (PCSX2 list is tested-working only) — see NO_BROKEN_COLLECTION in apply.py.
- Known bias: when several source entries share a normalized title, match3 takes the BEST tier (regions/versions can overstate Playable). Revisit if verdicts look rosy.
- Tier maps live in each adapter (TIER_MAP); config.yaml supplies romm_platform_id and source.
- existing_collection_ids: [1, 2] or "- 1" list form, union of config.yaml + config.local.yaml; unparseable aborts.
- apply.py aborts when an untracked collection already has our name (lost state/). --adopt takes it over only if
  its description says this tool made it; it is a human decision, never add it to refresh.sh.
- write_source(minimum=) floors: fewer RATED entries than plausible aborts and keeps the previous source file.
- Dolphin fetcher doesn't cache transient errors (retried next run); region tags are stripped from page titles.

## Architecture (2026-12-26 refactor)
- Source adapters: every fetchers/<source>.py writes cache/source_<source>.json in ONE normalized shape
  (titles[], ids[], status, tier) - see fetchers/common.py. Status->tier maps (TIER_MAP) live in each adapter.
  "--from-cache" rebuilds the normalized file from the raw cache offline. Platform->source = "source:" in config.yaml.
  match3.load_source() is generic; a missing source file is an error (CI dolphin writes an empty "skipped" source).
- Overrides (overrides.py): header action<TAB>key<TAB>src_title<TAB>note; keys file:<fs_name> (default),
  sha1:/md5:/crc:, or legacy id:. Stale keys and force titles missing from the source are printed and recorded
  in the report under override_problems. scripts/migrate_overrides.py converted the old rom_id files.
- apply.py plans against LIVE RomM membership (GET /api/collections/{id} -> rom_ids), not state/. A deleted
  collection is recreated; a tracked id whose name changed aborts; drift vs state/ is reported; membership is
  verified after sync. Without --apply (or with dry_run) it prints the read-only plan.

## Matching passes (2026-12-26, round 2)
match3 runs, per rom, after accessory/nongame filtering and serial/title-id joins:
  1 title-exact (file name, then RomM name)   2 title-brand (Disney/Pixar/DreamWorks/... prefix dropped)
  3 title-tokenset (same words, any order, >=2 tokens)   4 alt-name (RomM alternative_names from
  ScreenScraper/IGDB/LaunchBox; a shortened alt that drops a non-numeric subtitle -> REVIEW, never auto)
  5 title-subset (prefix/suffix rules)   6 title-fuzzy (guards unchanged)
- Sequel numbers (title_numbers / number_conflict): fuzzy and suffix matches never cross "3" vs "5" or "2" vs
  nothing. RomM names can be the wrong game of a series (file FF XI, name FF XIII): the file name wins, and a
  name-only hit whose number contradicts the file goes to review ("name-file-number").
- Xbox ids without a two-letter publisher code are ignored (usable_id): FFED2000 is on every add-on disc.
- nongame bucket: demo/trade-demo/kiosk builds, magazine & sampler discs. Not matched, in no collection
  (a demo build is not the retail game, so it does not inherit the game's verdict).
- fetch_romm.py stores alt_names, regions, revision per rom; re-run it after upgrading.
- Every match3 run writes reports/<p>_changes.json (added / removed / promoted / demoted vs the previous
  run) and prints a one-line summary; report.py renders <p>_CHANGES.csv and <p>_NONGAME.csv; refresh.sh
  collects reports/csv/CHANGES.txt.

## Review UI (2026-12-26, round 3)
- review_ui.py: stdlib http.server, 127.0.0.1:8765 default (PORT env / --port / --host). Reads reports/ + cache/,
  writes ONLY overrides/*.tsv via overrides.append(). POSTs require header X-Requested-With: review-ui.
  A force must name a title that exists in the platform's normalized source list.
- overrides.resolve(): LAST rule per rom wins (append-only ledger); earlier conflicting rules are reported as
  "superseded" in override_problems, not printed.

## RomM title audit (2026-12-27)
- audit_names.py compares RomM titles with file names (reuses match3's normalizing and number rules). Read-only.
  Works on any RomM platform (--all for every one); sets whose file names are short set names are skipped. Owners are looked up across all platforms audited in the same run.

- fix_names.py writes titles, only from overrides/titles.tsv (approved by a person) and only with --apply and
  dry_run: false. Send ONLY `name` to PUT /api/roms/{id}: the endpoint runs fs_name through sanitize_filename and
  RENAMES THE FILE ON DISK if that changes it, hence rename_risk().
- RomM 5.5.2 scans and titles (from its source: handler/scan/merge.py): Quick/New platforms keep them; Complete
  replaces them; Update/Unmatched/Hashes keep a name unless it equals the file name without tags or a name some
  provider gave. locked_fields covers only cover and manual.
- A match removed by hand is not remembered: Unmatched and Complete scans look the game up again; Update only
  refreshes the providers that already have an id.

## Wrong metadata matches (2026-12-27)
- find_matches.py is read-only: it only lists proposals. Wrong IGDB ids come from Hasheous' hash mapping, so a fix
  has to clear hasheous_id too: an Update scan asks every provider that still has an id, and Hasheous would restore it.
- PUT /api/roms/{id}: an empty id clears that match; a changed ss_id or launchbox_id refetches name, summary, cover
  and screenshots, so send `name` as well to keep the title. IGDB is not enabled here, so a new igdb_id fetches nothing.
- ScreenScraper cover links contain a developer password: never write them to a report. state/match_backups/ holds
  full records with such links: never commit or share it.
- ScreenScraper's name search matches the exact text and stores "Main : Sub", so "Main: Sub" finds nothing; search the
  subtitle, main title or longest word. RomM returns an empty list when the ScreenScraper quota is used up, no error.
- fix_matches.py writes only rows a person marked yes. RomM keeps a new ss_id/launchbox_id even when the provider
  returned nothing, so it checks that <provider>_metadata was filled. RomM refetches media only for a CHANGED ss_id or
  launchbox_id, so a cover that came from a cleared match is replaced by sending url_cover. On a LaunchBox refetch RomM
  may pick another region's picture, so a listed cover that is not ScreenScraper's is always sent as url_cover. Summary and screenshots of
  the old match can stay when the new record has none: look at the results.
- With PLAYMATCH_API_ENABLED, RomM submits every manual match to a public index (off here; see /api/heartbeat).

## Tier policy (owner decision 2026-12-26)
- Playable = completable start to finish, glitches allowed. Partial = gets in-game but significant/blocking issues.
  Broken = never reaches gameplay. No "playable-issues" tier and no Untested collection.
- yuzu 2 "Okay" (major glitches, playable start to finish) -> playable; 3 "Bad" -> partial.
- Dolphin stars: 5 Perfect, 4 Playable -> playable; 3 Starts -> partial; 2 Intro/Menu, 1 Broken -> broken.
- Xenia "Gameplay" ("reaches gameplay but has significant issues") stays partial.

