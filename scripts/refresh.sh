#!/bin/sh
# Refresh every platform that already has collections (state/*.json).
# Safe by construction: apply.py --apply only touches collection ids tracked
# in state/, never deletes roms, never touches safety.existing_collection_ids.
#
# Env:  ROMM_BASE_URL   your RomM instance (see config.local.yaml fallback)
#       ROMM_API_TOKEN   bot user's API token
#       REPORTS_DIR      optional: copy review CSVs here when done (e.g. a NAS mount)
set -e
cd "$(dirname "$0")/.."
for state in state/*.json; do
  p=$(basename "$state" .json)
  echo "=== $p ==="
  case "$p" in
    ps2) python3 fetchers/pcsx2_site.py ;;
    ps3) python3 fetchers/rpcs3_api.py ;;
    xbox360) python3 fetchers/xenia_canary.py ;;
    switch) python3 fetchers/yuzu_compat.py ;;
    dreamcast) python3 fetchers/redream_compat.py ;;
    psvita) python3 fetchers/vita3k_issues.py ;;
    wii|ngc) python3 fetchers/dolphin_wiki.py ;;
    xbox) python3 fetchers/xemu_site.py ;;
  esac
  python3 fetch_romm.py "$p"
  python3 match3.py "$p"
  python3 apply.py "$p" --apply
  python3 report.py "$p"
done
if [ -n "$REPORTS_DIR" ] && [ -d "$REPORTS_DIR" ]; then
  cp reports/csv/*.csv reports/csv/*.txt "$REPORTS_DIR"/ 2>/dev/null || true
fi
echo "refresh complete"
