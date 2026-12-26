#!/bin/sh
# Refresh all platforms that already have collections (state/*.json).
# Safe by construction: apply.py --apply only touches collection ids tracked
# in state/, never deletes roms, never touches safety.existing_collection_ids.
# Run from repo root. Requires ROMM_BASE_URL + ROMM_API_TOKEN in env
# (OpenClaw injects the token via the secret store binding).
set -e
cd "$(dirname "$0")/.."
FETCHERS="ps2:fetchers/pcsx2_site.py ps3:fetchers/rpcs3_api.py xbox360:fetchers/xenia_canary.py switch:fetchers/yuzu_compat.py dreamcast:fetchers/redream_compat.py psvita:fetchers/vita3k_issues.py wii+ngc:fetchers/dolphin_wiki.py"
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
    xbox) python3 fetchers/xemu_site.py ;;
    wii|ngc) python3 fetchers/dolphin_wiki.py ;;
  esac
  python3 fetch_romm.py "$p"
  python3 match3.py "$p"
  python3 apply.py "$p" --apply
  python3 report.py "$p"
done
if [ -d /home/node/goldclaw/romm-playability/reports ]; then
  cp reports/csv/*.csv reports/csv/*.txt /home/node/goldclaw/romm-playability/reports/ 2>/dev/null || true
fi
echo "refresh complete"
