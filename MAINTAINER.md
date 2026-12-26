# AGENTS.md — working notes for AI agents on this repo

## Hard rules (library safety — do not violate)
- This tool operates on a LIVE RomM library. **Never delete roms, files, saves, or collections** — not via API, not "to clean up".
- Collections listed in `config.yaml → safety.existing_collection_ids` belong to the human and are read-only forever.
- Writes require BOTH `--apply` and `dry_run: false`. Never flip `dry_run` yourself; the human flips it.
- Only collections created by this tool (tracked in `state/<platform>.json → collection_ids`) may be updated by `apply.py`.
- Prefer smart collections (self-healing filters) over manual membership edits.

## Network topology (how connections work from the OpenClaw gateway container)
- RomM: use `https://<your-romm-host>` set via `ROMM_BASE_URL` (or `romm.base_url` in config.yaml). On a gateway with a secret-egress proxy, HTTPS is mandatory — the proxy only substitutes `$ROMM_API_TOKEN` into HTTPS destinations, and plain-HTTP/LAN targets never receive the secret. Do NOT bypass the proxy for the RomM host; bypass it only for public data sources.
- Public data sources (pcsx2.net, rpcs3.net, api.github.com...): **bypass** the egress proxy with `urllib.request.build_opener(urllib.request.ProxyHandler({}))` — the proxy 403s CONNECT for non-allowlisted hosts. curl equivalent: `--noproxy '*'`.
- wiki.pcsx2.net is Cloudflare-protected; do not hammer it. Use the JSON embedded in pcsx2.net/compat instead (fetchers/pcsx2_site.py discovers it from webpack chunks; if it breaks, the site re-hashed its bundles).

## RomM API gotchas (verified against RomM 5.5.2)
- `/api/roms` filter param is **`platform_ids`** (plural). `platform_id` is silently ignored → returns the entire library (~140k roms). `with_total=true` to count. `limit` max 1000; slim fields via `with_files=false` if possible.
- User agent must look like a real client; bare `Python-urllib` gets 403 from some paths.
- Collections: POST /api/collections (virtual, multipart form; `is_public` is a QUERY param, not a form field — form field silently creates a private collection), POST /api/collections/smart (form with `filter_criteria` = JSON **string**), roms: PUT /api/roms/<id> with `{"tags":[...]}` replaces tags — always GET-merge-PUT, never clobber existing tags.
- Token scopes: check with `/api/users/me` (`oauth_scopes`) before assuming write access.

## Multi-platform additions (2026-12-26)
- Sources: xenia-manager/database (xbox360; MERGE stable+canary, canary wins), flathub mirror of archived yuzu compatibility_list.json (switch; enum 0 Perfect,1 Great,2 Okay,3 Bad,4 Unplayable,5 Crashes,99 not-tested — verified vs known titles), redream.io HTML table (dreamcast), Vita3K/compatibility GitHub issues (psvita; issue title ends `[PCSG00783]` = RomM title_id; one *Status label* per issue: Playable / Ingame + / Ingame - / Intro / Bootable), wiki.dolphin-emu.org (wii/ngc).
- Dolphin wiki is behind **Anubis** PoW: embedded `anubis_challenge` JSON → sha256(randomData+nonce) with `difficulty` leading ZERO HEX DIGITS (not bits) → `/.within.website/x/cmd/anubis/api/pass-challenge?id=&response=<hex>&nonce=&elapsedTime=<ms>`; wait ≥3s before submit or get 403. Cookie lasts ~7 days. API action endpoints are gone; scrape infobox `title="Category:N stars (Rating)"` (5=Perfect…1=Unplayable) from each game page. fetchers/dolphin_wiki.py is resumable via cache/dolphin_ratings.json.
- Vita3K via GitHub issues needs a token for volume (anonymous 60 req/h caps ~35 pages); `gh auth token` fallback built in.
- Dead ends (verified dead/moved Dec 2026): melonds.com, data.duckstation.org, compat.xemu.app, api.sudachi-emu.org (DNS dead), ppsspp.org/compat, simple64.github.io list, project64 wiki, api.citra-emu.org, wiki SOLR sosw.dolphin-emu.org (403), redump.org, web.archive.org (503). Don't re-probe these.
- Platform ids for THIS instance live in config.local.yaml `platforms:` (plat_config.py). Sample has EXAMPLE values.
- report.py renders the review CSVs; NAS copy at /home/node/goldclaw/romm-playability/reports (utf-8-sig, Excel-safe).

## Matching notes
- PS2 No-Intro filenames have no disc serial/CRC tokens; the wiki `crc` field is the executable CRC. PS2 matching is title-based: strip region/rev parentheticals, guard year tokens (Backyard Baseball '10 ≠ ...2009), fuzzy ≥0.92 auto, 0.80–0.92 → review list only.
- PS3: serial regex `[A-Z]{4}\d{5}` in filename works well; RPCS3 export is serial-keyed.
- PCSX2 dataset is a *tested-working* list; absence ≠ broken. Don't create a Not-Playable collection from PCSX2 alone.

## Conventions
- Python stdlib only (target env is a rootless container; no pip).
- Everything fetched goes under `cache/` (git-ignored) with fetch time recorded.
- Reports in `reports/`, applied state in `state/`, human-auditable TSVs in `mapping/` and `overrides/` (overrides always win over source verdicts).
