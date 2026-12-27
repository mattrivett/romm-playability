cd "$(dirname "$0")/.." || exit 1
mkdir -p reports/csv
: > reports/csv/CHANGES.txt
failed=""

refresh_one() {
  p=$1
  # rom list first: the dolphin fetcher looks up the titles in it
  src=$(python3 plat_config.py source "$p") &&
  python3 fetch_romm.py "$p" &&
  python3 "fetchers/$src.py" &&
  python3 match3.py "$p" &&
  python3 apply.py "$p" --apply &&
  python3 report.py "$p" &&
  python3 -c "import json;print(json.load(open('reports/$p'+'_changes.json'))['summary'])" >> reports/csv/CHANGES.txt
}

for state in state/*.json; do
  [ -e "$state" ] || { echo "no state/*.json: nothing to refresh"; exit 1; }
  p=$(basename "$state" .json)
  echo "=== $p ==="
  if ! refresh_one "$p"; then
    echo "FAILED: $p (see output above)"
    echo "$p: FAILED this run, not refreshed" >> reports/csv/CHANGES.txt
    failed="$failed $p"
  fi
done
echo "--- what changed this run ---"
cat reports/csv/CHANGES.txt
if [ -n "$REPORTS_DIR" ] && [ -d "$REPORTS_DIR" ]; then
  cp reports/csv/*.csv reports/csv/*.txt "$REPORTS_DIR"/ 2>/dev/null || true
fi
if [ -n "$failed" ]; then
  echo "refresh finished with failures:$failed"
  exit 1
fi
echo "refresh complete"
