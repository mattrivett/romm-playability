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

## Matching notes
- PS2 No-Intro filenames have no disc serial/CRC tokens; the wiki `crc` field is the executable CRC. PS2 matching is title-based: strip region/rev parentheticals, guard year tokens (Backyard Baseball '10 ≠ ...2009), fuzzy ≥0.92 auto, 0.80–0.92 → review list only.
- PS3: serial regex `[A-Z]{4}\d{5}` in filename works well; RPCS3 export is serial-keyed.
- PCSX2 dataset is a *tested-working* list; absence ≠ broken. Don't create a Not-Playable collection from PCSX2 alone.

## Conventions
- Python stdlib only (target env is a rootless container; no pip).
- Everything fetched goes under `cache/` (git-ignored) with fetch time recorded.
- Reports in `reports/`, applied state in `state/`, human-auditable TSVs in `mapping/` and `overrides/` (overrides always win over source verdicts).
