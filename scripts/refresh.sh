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
mkdir -p reports/csv
: > reports/csv/CHANGES.txt
for state in state/*.json; do
  p=$(basename "$state" .json)
  echo "=== $p ==="
  src=$(python3 plat_config.py source "$p")
  python3 "fetchers/$src.py"
  python3 fetch_romm.py "$p"
  python3 match3.py "$p"
  python3 apply.py "$p" --apply
  python3 report.py "$p"
  python3 -c "import json;print(json.load(open('reports/$p'+'_changes.json'))['summary'])" >> reports/csv/CHANGES.txt
done
echo "--- what changed this run ---"
cat reports/csv/CHANGES.txt
if [ -n "$REPORTS_DIR" ] && [ -d "$REPORTS_DIR" ]; then
  cp reports/csv/*.csv reports/csv/*.txt "$REPORTS_DIR"/ 2>/dev/null || true
fi
echo "refresh complete"
