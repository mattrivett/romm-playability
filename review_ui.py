#!/usr/bin/env python3
"""review_ui.py - local web page for resolving review / unmatched games.

Replaces hand-editing overrides/<platform>_review.tsv. For each platform it
lists the matcher's REVIEW items (near-misses) and UNMATCHED games; you can
accept the suggested source title, search the source list for a different
one, or block the rom. Every decision is APPENDED to the ledger
(overrides.append, keyed on file name), and "Re-run matcher" refreshes the
report so you can see the effect immediately.

Nothing here talks to RomM: it reads cache/ + reports/ and writes overrides/.

  python3 review_ui.py                              # http://127.0.0.1:8765
  python3 review_ui.py --port 9000 --host 0.0.0.0   # LAN (no auth: trusted networks only)

stdlib only.
"""
import difflib
import json
import os
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import match3  # noqa: E402
import overrides  # noqa: E402

_source_cache = {}


def platforms():
    """Platforms that have a match report."""
    d = f"{ROOT}/reports"
    if not os.path.isdir(d):
        return []
    return sorted(f[:-len("_dryrun_v3.json")] for f in os.listdir(d) if f.endswith("_dryrun_v3.json"))


def _valid_platform(p):
    if p not in platforms():
        raise ValueError(f"unknown platform {p!r}")
    return p


def load_report(p):
    with open(f"{ROOT}/reports/{p}_dryrun_v3.json") as f:
        return json.load(f)


def load_roms(p):
    with open(f"{ROOT}/cache/roms_{p}.json") as f:
        return {r["id"]: r for r in json.load(f)}


def source_index(p):
    """(mtime-cached) list of (normalized key, display title, tier, status)."""
    import plat_config
    path = f"{ROOT}/cache/source_{plat_config.source(p)}.json"
    mtime = os.path.getmtime(path)
    hit = _source_cache.get(p)
    if hit and hit[0] == mtime:
        return hit[1]
    by_title, _, tier_of, _ = match3.load_source(p)
    idx = [(k, v[0].get("title"), tier_of(v[0]), v[0].get("status")) for k, v in by_title.items()]
    _source_cache[p] = (mtime, idx)
    return idx


def search(p, q, limit=20):
    """Source titles for a free-text query: substring hits first, then fuzzy."""
    nq = match3.norm_title(q)
    if not nq:
        return []
    scored = []
    for k, title, tier, status in source_index(p):
        if nq in k:
            s = 2.0 - len(k) / 1000.0          # substring: rank above fuzzy, shorter first
        else:
            s = difflib.SequenceMatcher(None, nq, k).ratio()
            if s < 0.6:
                continue
        scored.append((s, title, tier, status))
    scored.sort(key=lambda x: -x[0])
    seen, out = set(), []
    for s, title, tier, status in scored:
        if title in seen:
            continue
        seen.add(title)
        out.append({"title": title, "tier": tier, "status": status, "score": round(min(s, 1.0), 2)})
        if len(out) >= limit:
            break
    return out


def items(p):
    """Review + unmatched rows with rom file name, alt names and current ledger decision."""
    rep, roms = load_report(p), load_roms(p)
    forced, blocked, _ = overrides.resolve(overrides.load(p), list(roms.values()))

    def row(kind, rid, title, near=None, score=None):
        r = roms.get(rid, {})
        decision = ("block" if rid in blocked else
                    f"force: {forced[rid]}" if rid in forced else None)
        return {"kind": kind, "rom_id": rid, "title": title, "fs_name": r.get("fs_name"),
                "alt_names": r.get("alt_names") or [], "near": near, "score": score,
                "decision": decision}
    out = [row("review", x["rom_id"], x["rom_title"], x.get("near"), x.get("score"))
           for x in rep.get("review_full", [])]
    out += [row("unmatched", x["rom_id"], x["title"]) for x in rep.get("unmatched_full", [])]
    return {"platform": p, "generated_at": rep.get("generated_at"),
            "counts": {"matched": rep.get("matched"), "review": len(rep.get("review_full", [])),
                       "unmatched": len(rep.get("unmatched_full", [])),
                       "nongame": len(rep.get("nongame", []))},
            "items": out}


def decide(p, rom_id, action, src_title="", note=""):
    """Append a force/block for rom_id (keyed on its file name)."""
    r = load_roms(p).get(int(rom_id))
    if not r or not r.get("fs_name"):
        raise ValueError(f"rom {rom_id} not in cache/roms_{p}.json")
    if action == "force":
        if src_title not in {t for _, t, _, _ in source_index(p)}:
            raise ValueError(f"{src_title!r} is not a title in the {p} source list")
    note = (note or "via review_ui").replace("\t", " ").replace("\n", " ")
    return overrides.append(p, action, f"file:{r['fs_name']}",
                            src_title if action == "force" else "", note)


def rematch(p):
    res = subprocess.run([sys.executable, f"{ROOT}/match3.py", p], capture_output=True, text=True,
                         cwd=ROOT, timeout=900)
    if res.returncode != 0:
        raise RuntimeError((res.stderr or res.stdout)[-800:])
    return "\n".join(l for l in res.stdout.splitlines()
                     if l.startswith(p + ":") or "changes" in l or l.startswith("STALE"))


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>romm-playability review</title>
<style>
body{font:14px system-ui,sans-serif;margin:0;background:#111;color:#ddd}
header{position:sticky;top:0;background:#1b1b1b;padding:10px 16px;border-bottom:1px solid #333;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
select,input,button{font:inherit;background:#222;color:#ddd;border:1px solid #444;border-radius:4px;padding:4px 8px}
button{cursor:pointer}button:hover{background:#333}.ok{border-color:#3a6}.bad{border-color:#a44}
main{padding:12px 16px}.row{border:1px solid #2a2a2a;border-radius:6px;padding:8px 10px;margin:6px 0;background:#181818}
.row.done{opacity:.45}.t{font-weight:600}.fs{color:#888;font-size:12px}
.kind{font-size:11px;padding:1px 6px;border-radius:8px;background:#333;margin-right:6px}.kind.review{background:#544a1c}.near{color:#9cf}
.res div{padding:2px 0}.tier-playable{color:#6c6}.tier-partial{color:#dc6}.tier-broken{color:#e66}.tier-untested{color:#999}
#msg{white-space:pre-wrap}
</style></head><body>
<header><b>Review</b><select id="plat"></select>
<label><input type="checkbox" id="hideDone" checked> hide decided</label>
<select id="kind"><option value="">review + unmatched</option><option value="review">review only</option><option value="unmatched">unmatched only</option></select>
<input id="filter" placeholder="filter titles" size="20"><button id="rematch">Re-run matcher</button>
<span id="counts"></span><span id="msg"></span></header><main id="list"></main>
<script>
var H={'Content-Type':'application/json','X-Requested-With':'review-ui'};
function $(s){return document.querySelector(s)}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
var data=null;
function api(path,body){return fetch(path,body?{method:'POST',headers:H,body:JSON.stringify(body)}:{}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||r.status);return j})})}
function msg(t,bad){var m=$('#msg');m.textContent=t;m.style.color=bad?'#e88':'#9c9'}
function load(){return api('/api/items?platform='+encodeURIComponent($('#plat').value)).then(function(j){data=j;render()})}
function el(html){var d=document.createElement('div');d.innerHTML=html;return d}
function render(){var c=data.counts;$('#counts').textContent='matched '+c.matched+' | review '+c.review+' | unmatched '+c.unmatched+' | not-a-game '+c.nongame;
 var f=$('#filter').value.toLowerCase(),k=$('#kind').value,hide=$('#hideDone').checked,L=$('#list');L.innerHTML='';
 data.items.forEach(function(it){if(k&&it.kind!==k)return;if(hide&&it.decision)return;
  if(f&&(it.title+' '+it.fs_name).toLowerCase().indexOf(f)<0)return;
  var h='<span class="kind '+it.kind+'">'+it.kind+'</span><span class="t">'+esc(it.title)+'</span><div class="fs">'+esc(it.fs_name)+'</div>';
  if(it.alt_names.length)h+='<div class="fs">aka: '+esc(it.alt_names.join(' | '))+'</div>';
  if(it.near)h+='<div>suggested: <span class="near">'+esc(it.near)+'</span> <span class="fs">('+esc(it.score)+')</span> <button class="ok acc">accept</button></div>';
  if(it.decision)h+='<div class="fs">decided: '+esc(it.decision)+'</div>';
  h+='<div><input class="q" size="40" placeholder="search source list"> <button class="s">search</button> <button class="bad blk">block (no match)</button></div><div class="res"></div>';
  var d=el(h);d.className='row'+(it.decision?' done':'');d.querySelector('.q').value=it.title;
  function force(t){api('/api/override',{platform:data.platform,rom_id:it.rom_id,action:'force',src_title:t}).then(function(){it.decision='force: '+t;msg('saved: '+it.title+' => '+t);render()},function(e){msg(e.message,1)})}
  if(it.near)d.querySelector('.acc').onclick=function(){force(it.near)};
  d.querySelector('.blk').onclick=function(){api('/api/override',{platform:data.platform,rom_id:it.rom_id,action:'block'}).then(function(){it.decision='block';msg('blocked: '+it.title);render()},function(e){msg(e.message,1)})};
  function doSearch(){api('/api/search?platform='+encodeURIComponent(data.platform)+'&q='+encodeURIComponent(d.querySelector('.q').value)).then(function(res){
   var R=d.querySelector('.res');R.innerHTML=res.results.length?'':'<span class="fs">no source titles found</span>';
   res.results.forEach(function(x){var e=el('<button class="ok">use</button> '+esc(x.title)+' <span class="tier-'+x.tier+'">['+x.tier+']</span> <span class="fs">'+esc(x.status)+' '+x.score+'</span>');
    e.querySelector('button').onclick=function(){force(x.title)};R.appendChild(e)})},function(e){msg(e.message,1)})}
  d.querySelector('.s').onclick=doSearch;d.querySelector('.q').onkeydown=function(e){if(e.key==='Enter')doSearch()};
  L.appendChild(d)})}
$('#rematch').onclick=function(){msg('re-running matcher...');api('/api/rematch',{platform:data.platform}).then(function(r){msg(r.summary);return load()},function(e){msg(e.message,1)})};
$('#hideDone').onchange=render;$('#kind').onchange=render;$('#filter').oninput=render;
api('/api/platforms').then(function(j){$('#plat').innerHTML=j.platforms.map(function(p){return '<option>'+esc(p)+'</option>'}).join('');$('#plat').onchange=load;if(j.platforms.length)load()});
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        sys.stderr.write("review_ui: " + (fmt % args) + "\n")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        try:
            if u.path in ("/", "/index.html"):
                body = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif u.path == "/api/platforms":
                self._json({"platforms": platforms()})
            elif u.path == "/api/items":
                self._json(items(_valid_platform(q.get("platform", ""))))
            elif u.path == "/api/search":
                self._json({"results": search(_valid_platform(q.get("platform", "")), q.get("q", ""))})
            else:
                self._json({"error": "not found"}, 404)
        except (ValueError, OSError) as e:
            self._json({"error": str(e)}, 400)

    def do_POST(self):
        # same-origin guard: browsers won't send a custom header cross-site without CORS
        if self.headers.get("X-Requested-With") != "review-ui":
            return self._json({"error": "missing X-Requested-With"}, 403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
            p = _valid_platform(body.get("platform", ""))
            if self.path == "/api/override":
                line = decide(p, body.get("rom_id"), body.get("action"), body.get("src_title", ""),
                              body.get("note", ""))
                self._json({"ok": True, "line": line})
            elif self.path == "/api/rematch":
                self._json({"ok": True, "summary": rematch(p)})
            else:
                self._json({"error": "not found"}, 404)
        except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as e:
            self._json({"error": str(e)}, 400)


def main():
    host, port = "127.0.0.1", int(os.environ.get("PORT") or 8765)
    args = sys.argv[1:]
    if "--host" in args: host = args[args.index("--host") + 1]
    if "--port" in args: port = int(args[args.index("--port") + 1])
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"review_ui: http://{host}:{port}/  (Ctrl-C to stop; writes overrides/*.tsv only)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
