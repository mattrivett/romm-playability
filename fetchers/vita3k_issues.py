#!/usr/bin/env python3
"""Vita3K (PS Vita) compat source: Vita3K/compatibility GitHub issues.

Each open issue = one title: "Game Name [PCSG00783]" with exactly one state
label: Playable / Ingame + / Ingame - / Intro / Bootable (+ bug labels).
Title id in brackets = the same format RomM stores in title_id.

Set GITHUB_TOKEN (or run `gh auth login`) for 5000 req/h; anonymous works but
60 req/h caps out before ~35 pages. Output: cache/vita3k_compat.json
"""
import json, os, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
REPO = "Vita3K/compatibility"
API = f"https://api.github.com/repos/{REPO}"

def gh_token():
    tok = os.environ.get("GITHUB_TOKEN", "")
    if tok: return tok
    try:
        gh = os.path.join(ROOT, "..", "bin", "gh")
        if not os.path.exists(gh): gh = "gh"
        out = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10)
        return out.stdout.strip()
    except Exception:
        return ""

def get(url, token):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "romm-playability/1.0",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token: headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(5):
        try:
            with NOPROXY.open(req, timeout=30) as r:
                return json.load(r), r.headers
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                wait = int(e.headers.get("Retry-After", "30") or 30)
                print(f"  rate-limited, sleeping {wait}s", flush=True)
                time.sleep(min(wait, 120)); continue
            if e.code == 404: return [], {}
            raise
    raise SystemExit("github api failed: " + url)

SOURCE = "vita3k_issues"
MIN_RATED = 2000  # about 60% of the Dec 2026 count; see common.write_source
RAW = f"{ROOT}/cache/vita3k_compat.json"
TIER_MAP = {"Playable": "playable", "Ingame +": "partial", "Ingame -": "partial",
            "Intro": "broken", "Bootable": "broken"}

def normalize(raw):
    return [common.entry([e.get("title")], e.get("status"), TIER_MAP.get(e.get("status"), "untested"),
                         ids=[e.get("title_id")])
            for e in raw if e.get("title") or e.get("title_id")]

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW)), minimum=MIN_RATED); return
    token = gh_token()
    if not token: print("no GitHub token found; anonymous mode (slow, may cap)")
    issues, page = [], 1
    while True:
        chunk, hdr = get(f"{API}/issues?state=open&per_page=100&page={page}", token)
        if not chunk: break
        issues.extend(c for c in chunk if "pull_request" not in c)
        print(f"  page {page}: {len(issues)} issues", flush=True)
        if len(chunk) < 100: break
        page += 1
    entries = []
    import re
    for it in issues:
        title = (it.get("title") or "").strip()
        m = re.search(r"\s*\[([A-Z0-9]{6,12})\]\s*$", title)
        tid = m.group(1) if m else None
        if tid and not re.match(r"^[A-Z]{4}[0-9]{5}$", tid):
            tid = None  # homebrew/unknown ids don't join to RomM title_id
        labels = {l["name"] for l in it.get("labels", [])}
        state = next((s for s in ("Playable", "Ingame +", "Ingame -", "Intro", "Bootable")
                      if s in labels), None)
        name = title[:m.start()].strip() if m else title
        if not state: continue
        entries.append({"title": name, "title_id": tid, "status": state})
    out = f"{ROOT}/cache/vita3k_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    common.save_raw(out, entries)
    common.write_source(SOURCE, normalize(entries), minimum=MIN_RATED)
    from collections import Counter
    print(f"vita3k: {len(entries)} titled issues -> {out}")
    print("status distribution:", dict(Counter(e["status"] for e in entries)))

if __name__ == "__main__":
    main()
