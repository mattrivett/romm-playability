#!/usr/bin/env python3
"""Render reports/<platform>_dryrun_v3.json -> review-friendly CSVs + summary.

Writes utf-8-sig (Excel-safe) CSVs:
  <p>_MATCHED.csv    rom_id,title,tier,src_status,src_title,how
  <p>_REVIEW.csv     rom_id,rom_title,closest_source_title,score,verdict,note
  <p>_UNMATCHED.csv  rom_id,title
  <p>_ACCESSORY.csv  rom_id,title
  <p>_SUMMARY.txt    headline counts

Usage: python3 report.py <platform> [<platform> ...]
Optionally --out DIR (default reports/csv). Also usable per-platform by loop.
"""
import csv, json, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))

def clean(s):
    if s is None: return ""
    return " ".join(str(s).replace("\n", " ").replace("\r", " ").split())

def main():
    plats = [a for a in sys.argv[1:] if not a.startswith("--")]
    outdir = f"{ROOT}/reports/csv"
    if "--out" in sys.argv:
        outdir = sys.argv[sys.argv.index("--out") + 1]
    os.makedirs(outdir, exist_ok=True)
    for p in plats:
        rep = json.load(open(f"{ROOT}/reports/{p}_dryrun_v3.json"))
        with open(f"{outdir}/{p}_MATCHED.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(["rom_id", "title", "tier", "src_status", "src_title", "how"])
            for r in rep["results"]:
                w.writerow([r["rom_id"], clean(r["title"]), r["tier"], clean(r.get("src_status")),
                            clean(r.get("src_title")), r["how"]])
        with open(f"{outdir}/{p}_REVIEW.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(["rom_id", "rom_title", "closest_source_title", "score", "verdict", "note"])
            for r in rep["review_full"]:
                w.writerow([r["rom_id"], clean(r["rom_title"]), clean(r.get("near")), r.get("score"), "", ""])
        with open(f"{outdir}/{p}_UNMATCHED.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(["rom_id", "title"])
            for r in rep["unmatched_full"]:
                w.writerow([r["rom_id"], clean(r["title"])])
        with open(f"{outdir}/{p}_ACCESSORY.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(["rom_id", "title"])
            for r in rep.get("accessory", []):
                w.writerow([r["rom_id"], clean(r["title"])])
        t = rep["tiers"]
        summ = (f"{p}: roms={rep['roms']} matched={rep['matched']} tiers={t} "
                f"review={len(rep['review_full'])} unmatched={len(rep['unmatched_full'])} "
                f"accessory={len(rep.get('accessory', []))}")
        open(f"{outdir}/{p}_SUMMARY.txt", "w").write(summ + "\n")
        print(summ)

if __name__ == "__main__":
    main()
