"""T19 — the human judgment form.

Serves one evidence bundle at a time on this machine, in a form built for
reading, and records the verdict. This is the instrument for T26 (about 25
runs judged blind) and T27 (the same runs judged again fourteen days later).

    python -m harness.form                  # pass 1, every unjudged bundle
    python -m harness.form --pass 2         # the delayed re-judgment
    python -m harness.form --limit 25       # stop after 25
    python -m harness.form --no-browser     # do not open a window

Three rules it enforces, because they are the ones a tired reviewer breaks:

1. **It never reads `data/run_manifest.jsonl`.** The version is not in the
   bundle and is not on the page. Nothing here can reveal it.
2. **The order is shuffled**, by a hash of the run id and the pass number, so
   runs do not arrive grouped by version or by scenario. The order is a
   function of the run id alone: reproducible, and provably independent of
   which build produced the run.
3. **It shows the reviewer what the model is sent, and nothing else, by
   default** (D-018). Screenshots and the console log are in the bundle and a
   person may want them, so they are one click away — and whether they were
   opened is recorded on the verdict, because a judgment made on more evidence
   than the model received is a different judgment.

Rows are appended to `data/human-verdicts.jsonl`, the file `harness.compare`
reads. A run already carrying a verdict for this pass is skipped.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import http.server
import json
import pathlib
import socketserver
import sys
import threading
import time
import urllib.parse
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
VERDICTS = ("satisfied", "not_satisfied", "uncertain")
LABEL = {"satisfied": "Satisfied",
         "not_satisfied": "Not satisfied",
         "uncertain": "Uncertain"}
HINT = {"satisfied": "The evidence shows the expected behaviour held.",
        "not_satisfied": "The evidence shows it did not hold.",
        "uncertain": "The evidence cannot settle it — about the evidence, not your confidence."}


def read_text_any(path: pathlib.Path) -> str:
    """Shared with harness.judge; kept local so this module stands alone."""
    raw = path.read_bytes()
    for bom, enc in ((b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"),
                     (b"\xef\xbb\xbf", "utf-8-sig")):
        if raw.startswith(bom):
            return raw.decode(enc)
    if b"\x00" in raw[:64]:
        return raw.decode("utf-16-be" if raw[0] == 0 else "utf-16-le")
    return raw.decode("utf-8")


def shown(path: pathlib.Path) -> str:
    """A path to print: relative to the repo when it is inside it."""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def order_key(run_id: str, pass_n: int) -> str:
    """A stable shuffle. Depends on the run id only, never on the version."""
    return hashlib.sha256(f"{pass_n}:{run_id}".encode()).hexdigest()


def judged(out: pathlib.Path, pass_n: int) -> set[str]:
    if not out.exists():
        return set()
    done = set()
    for line in read_text_any(out).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("verdict") in VERDICTS and int(r.get("pass", 1)) == pass_n:
            done.add(r.get("run_id"))
    return done


def bundles(pass_n: int, out: pathlib.Path, limit: int) -> list[pathlib.Path]:
    done = judged(out, pass_n)
    found = [p.parent for p in EVIDENCE.glob("*/trace.json")]
    todo = sorted((b for b in found if b.name not in done),
                  key=lambda b: order_key(b.name, pass_n))
    return todo[:limit] if limit else todo


# ---------------------------------------------------------------- rendering

CSS = """
:root { --ink:#101828; --paper:#F7F7F4; --teal:#2A6558; --rust:#B04A15;
        --muted:#4A5568; --line:#D8D6CC; }
* { box-sizing:border-box }
body { margin:0; background:var(--paper); color:var(--ink);
       font:17px/1.55 -apple-system,"Segoe UI",system-ui,sans-serif; }
.wrap { max-width:1100px; margin:0 auto; padding:28px 24px 120px }
.bar { display:flex; justify-content:space-between; align-items:baseline;
       border-bottom:2px solid var(--line); padding-bottom:12px; margin-bottom:26px }
.bar b { font-size:20px } .bar span { color:var(--muted); font-size:15px }
h1 { font-size:27px; margin:0 0 4px }
.mono { font-family:"JetBrains Mono",Consolas,monospace }
.card { background:#fff; border:1px solid var(--line); border-left:4px solid var(--teal);
        padding:20px 22px; margin-bottom:24px }
.card h2 { font-size:15px; letter-spacing:1.2px; text-transform:uppercase;
           color:var(--rust); margin:0 0 14px; font-family:"JetBrains Mono",Consolas,monospace }
.kv { display:grid; grid-template-columns:168px 1fr; gap:7px 18px; margin:0 }
.kv dt { color:var(--muted); font-size:15px }
.kv dd { margin:0 }
.expect { background:#FBF2EA; border-left:4px solid var(--rust); padding:14px 16px;
          margin:16px 0 0; font-size:18px }
.step { border-top:1px solid var(--line); padding:13px 0 }
.step:first-of-type { border-top:none }
.n { display:inline-block; min-width:30px; color:var(--rust); font-weight:700;
     font-family:"JetBrains Mono",Consolas,monospace }
.act { font-weight:600 } .det { color:var(--muted) }
.meta { font-family:"JetBrains Mono",Consolas,monospace; font-size:14px; color:var(--muted);
        margin-left:30px }
.text { margin:7px 0 0 30px; padding:9px 12px; background:#F2F0E9;
        border-left:3px solid var(--line); font-size:15px; white-space:pre-wrap }
.err { border-left-color:var(--rust); color:var(--rust) }
details { margin-top:22px; border-top:1px dashed var(--line); padding-top:14px }
summary { cursor:pointer; color:var(--rust); font-weight:600; font-size:15px }
.warn { font-size:14px; color:var(--muted); margin:8px 0 14px }
.shot { margin:14px 0 } .shot img { max-width:100%; border:1px solid var(--line) }
.shot p { font-family:"JetBrains Mono",Consolas,monospace; font-size:13px; color:var(--muted); margin:0 0 5px }
form { position:fixed; left:0; right:0; bottom:0; background:#fff;
       border-top:2px solid var(--ink); padding:14px 24px }
.inner { max-width:1100px; margin:0 auto; display:flex; gap:16px; align-items:flex-end }
.verd { display:flex; gap:8px } .verd label { cursor:pointer }
.verd input { position:absolute; opacity:0; width:0 }
.verd span { display:block; border:2px solid var(--line); padding:9px 15px; font-weight:600; font-size:15px }
.verd input:checked + span { border-color:var(--rust); background:#FBF2EA; color:var(--rust) }
textarea { font:14px/1.45 "JetBrains Mono",Consolas,monospace; padding:8px 10px;
           border:1px solid var(--line); resize:vertical; width:100% }
.fields { flex:1; display:flex; gap:12px }
.fields div { flex:1 } .fields label { display:block; font-size:13px; color:var(--muted) }
button { font-size:16px; font-weight:700; padding:12px 26px; border:none;
         background:var(--teal); color:#fff; cursor:pointer }
button:disabled { background:#B6B2A4; cursor:not-allowed }
.skip { color:var(--muted); font-size:14px; align-self:center }
.done { text-align:center; padding:90px 20px }
.done h1 { font-size:34px }

/* --export: the same form, filled in and inert */
.snap { border-top:2px solid var(--ink); margin-top:22px; padding-top:16px }
.snap .inner { display:flex; gap:16px; align-items:flex-start; max-width:none }
.snap .verd { padding-top:19px }
.snap .ta { font:14px/1.5 "JetBrains Mono",Consolas,monospace; padding:9px 11px;
            border:1px solid var(--line); background:#F7F7F4; white-space:pre-wrap;
            min-height:58px; color:var(--ink) }
.snap .verd span { opacity:.45 }
.snap .verd .on span { opacity:1; border-color:var(--rust); background:#FBF2EA; color:var(--rust) }
.snap textarea { background:#F7F7F4; color:var(--ink) }
.snap .stamp { font-size:13px; color:var(--muted); margin:10px 0 0;
               font-family:"JetBrains Mono",Consolas,monospace }
.ex { max-width:1100px; margin:0 auto; padding:28px 24px 60px }
.ex > h1 { font-size:30px; margin:0 0 6px }
.ex > p.lead { color:var(--muted); font-size:15px; margin:0 0 30px }
.run { border:1px solid var(--line); background:#fff; padding:22px 24px; margin-bottom:28px }
.run > h2.rid { font-size:14px; letter-spacing:1.2px; color:var(--rust); margin:0 0 16px;
                font-family:"JetBrains Mono",Consolas,monospace; text-transform:uppercase }
"""

JS = """
const f = document.getElementById('f');
if (f) {
  const ok = () => {
    const v = f.querySelector('input[name=verdict]:checked');
    document.getElementById('go').disabled = !v;
  };
  f.querySelectorAll('input[name=verdict]').forEach(r => r.addEventListener('change', ok));
  ok();
  document.querySelectorAll('details').forEach(d => d.addEventListener('toggle', () => {
    if (d.open) document.getElementById('opened').value = '1';
  }));
}
"""


def esc(v) -> str:
    return html.escape(str(v), quote=True)


def render_steps(steps: list[dict]) -> str:
    out = []
    for s in steps:
        bits = [f'<div class="step"><span class="n">{esc(s.get("step", "?"))}</span>'
                f'<span class="act">{esc(s.get("action", ""))}</span> '
                f'<span class="det">{esc(s.get("detail", ""))}</span>']
        meta = []
        if s.get("url"):
            meta.append(f'url {esc(s["url"])}')
        if s.get("http_status") is not None:
            meta.append(f'status {esc(s["http_status"])}')
        if meta:
            bits.append(f'<div class="meta">{" &nbsp;·&nbsp; ".join(meta)}</div>')
        for key, cls in (("visible_text", "text"), ("message", "text"), ("error", "text err")):
            if s.get(key):
                bits.append(f'<div class="{cls}">{esc(s[key])}</div>')
        bits.append("</div>")
        out.append("".join(bits))
    return "".join(out)


def render_extra(bundle: pathlib.Path, steps: list[dict]) -> str:
    """Screenshots and the console log — more than the model is given."""
    parts = []
    shots = [s for s in steps if s.get("screenshot")]
    if shots:
        imgs = "".join(
            f'<div class="shot"><p>step {esc(s.get("step"))} · {esc(s["screenshot"])}</p>'
            f'<img src="/r/{esc(bundle.name)}/{urllib.parse.quote(s["screenshot"])}" '
            f'alt="step {esc(s.get("step"))}"></div>' for s in shots)
        parts.append(f"<details><summary>Screenshots ({len(shots)})</summary>"
                     f'<p class="warn">The model is given the file names, not the images. '
                     f"Opening this is recorded on your verdict.</p>{imgs}</details>")
    log = bundle / "console.log"
    if log.exists():
        body = read_text_any(log).strip()
        if body:
            parts.append(f"<details><summary>Console log</summary>"
                         f'<p class="warn">Not sent to the model. Opening this is recorded '
                         f'on your verdict.</p><div class="text">{esc(body[:8000])}</div></details>')
    return "".join(parts)


def page(bundle: pathlib.Path, pass_n: int, n: int, total: int) -> str:
    trace = json.loads((bundle / "trace.json").read_text(encoding="utf-8"))
    sc = trace["scenario"]
    net = bundle / "network.jsonl"
    net_rows = [l for l in (read_text_any(net).splitlines() if net.exists() else []) if l.strip()]
    net_html = ""
    if net_rows:
        net_html = ('<div class="card"><h2>Network — sent to the model</h2>'
                    f'<div class="text">{esc(chr(10).join(net_rows[:120]))}</div></div>')
    runner_err = ""
    if trace.get("runner_error"):
        runner_err = (f'<div class="text err"><b>Runner error.</b> '
                      f'{esc(trace["runner_error"])}</div>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Judging {esc(sc['id'])} · {esc(bundle.name[:8])}</title><style>{CSS}</style></head><body>
<div class="wrap">
<div class="bar"><b>Run {n} of {total}</b>
<span>pass {pass_n} &nbsp;·&nbsp; run <span class="mono">{esc(bundle.name)}</span>
&nbsp;·&nbsp; the version is not shown, and is not in this bundle</span></div>

<div class="card"><h2>The scenario — written before any version was built</h2>
<h1>{esc(sc['id'])}</h1>
<dl class="kv">
<dt>Category</dt><dd>{esc(sc['category'])}</dd>
<dt>Severity</dt><dd>{esc(sc['severity'])}</dd>
<dt>Requirements</dt><dd>{esc(sc['requirements'])}</dd>
<dt>Preconditions</dt><dd>{esc(sc['preconditions'])}</dd>
<dt>User action</dt><dd>{esc(sc['user_action'])}</dd>
</dl>
<div class="expect"><b>Expected behaviour.</b> {esc(sc['expected_behaviour'])}</div>
<div class="expect"><b>Expected evidence.</b> {esc(sc['expected_evidence'])}</div>
</div>

<div class="card"><h2>What happened — {len(trace.get('steps', []))} steps</h2>
{render_steps(trace.get('steps', []))}
{runner_err}
<div class="text"><b>Final state.</b> {esc(trace.get('final_state', ''))}</div>
{render_extra(bundle, trace.get('steps', []))}
</div>

{net_html}
</div>

<form id="f" method="post" action="/verdict">
<input type="hidden" name="run_id" value="{esc(bundle.name)}">
<input type="hidden" name="pass" value="{pass_n}">
<input type="hidden" name="opened" id="opened" value="0">
<div class="inner">
<div class="verd">
{''.join(f'<label title="{esc(HINT[v])}"><input type="radio" name="verdict" value="{v}">'
         f'<span>{LABEL[v]}</span></label>' for v in VERDICTS)}
</div>
<div class="fields">
<div><label for="e">Evidence you are relying on — one per line</label>
<textarea id="e" name="evidence" rows="2"></textarea></div>
<div><label for="nt">Why</label><textarea id="nt" name="note" rows="2"></textarea></div>
</div>
<button id="go" type="submit" disabled>Record</button>
<a class="skip" href="/skip/{esc(bundle.name)}">skip</a>
</div>
</form>
<script>{JS}</script></body></html>"""


def recorded(out: pathlib.Path) -> dict[str, dict]:
    """The first usable verdict per run, as the report reads them."""
    got: dict[str, dict] = {}
    if not out.exists():
        return got
    for line in read_text_any(out).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("verdict") in VERDICTS:
            got.setdefault(r.get("run_id", ""), r)
    return got


def snapshot(bundle: pathlib.Path, rec: dict) -> str:
    """One run, as the form looked when the verdict was recorded. Inert."""
    trace = json.loads((bundle / "trace.json").read_text(encoding="utf-8"))
    sc = trace["scenario"]
    verd = rec.get("verdict")
    ev = "\n".join(rec.get("evidence") or [])
    return f"""<div class="run"><h2 class="rid">run {esc(bundle.name)}</h2>
<div class="card"><h2>The scenario</h2><h1>{esc(sc['id'])}</h1>
<dl class="kv">
<dt>Category</dt><dd>{esc(sc['category'])}</dd>
<dt>Severity</dt><dd>{esc(sc['severity'])}</dd>
<dt>Requirements</dt><dd>{esc(sc['requirements'])}</dd>
<dt>User action</dt><dd>{esc(sc['user_action'])}</dd>
</dl>
<div class="expect"><b>Expected behaviour.</b> {esc(sc['expected_behaviour'])}</div></div>
<div class="card"><h2>What happened — {len(trace.get('steps', []))} steps</h2>
{render_steps(trace.get('steps', []))}
<div class="text"><b>Final state.</b> {esc(trace.get('final_state', ''))}</div></div>
<div class="snap"><div class="inner">
<div class="verd">
{''.join(f'<label class="{"on" if v == verd else ""}">'
         f'<span>{LABEL[v]}</span></label>' for v in VERDICTS)}
</div>
<div class="fields">
<div><label>Evidence I relied on</label><div class="ta">{esc(ev)}</div></div>
<div><label>Why</label><div class="ta">{esc(rec.get("note", ""))}</div></div>
</div></div>
<p class="stamp">recorded {esc(rec.get("judged_at", "—"))}
{" · screenshots or the console log were opened" if rec.get("saw_extra_evidence") else ""}</p>
</div></div>"""


def export_page(bundles: list[pathlib.Path], out: pathlib.Path, pass_n: int) -> str:
    rec = recorded(out)
    done = [b for b in bundles if b.name in rec]
    body = "".join(snapshot(b, rec[b.name]) for b in done)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Human judgments — pass {pass_n}</title><style>{CSS}</style></head><body>
<div class="ex"><h1>Human judgment form — what I recorded</h1>
<p class="lead">{len(done)} run(s), pass {pass_n}, read from
<span class="mono">{esc(shown(out))}</span>. The version of the application is not shown here
and was not shown while judging. Each verdict was written before the model was asked.</p>
{body or '<p class="lead">No verdicts recorded yet.</p>'}</div></body></html>"""


def done_page(pass_n: int, out: pathlib.Path) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Pass {pass_n} complete</title><style>{CSS}</style></head><body>
<div class="done"><h1>Nothing left to judge in pass {pass_n}.</h1>
<p>Verdicts are in <span class="mono">{esc(shown(out))}</span>.</p>
<p class="warn">Compare them with the model only after this pass is finished:<br>
<span class="mono">python -m harness.compare --judge data/verdicts.jsonl --human {esc(shown(out))}</span></p>
<p class="warn">Close this window and stop the server with Ctrl-C.</p></div></body></html>"""


# ------------------------------------------------------------------ serving

class State:
    def __init__(self, pass_n: int, out: pathlib.Path, limit: int):
        self.pass_n, self.out, self.limit = pass_n, out, limit
        self.skipped: set[str] = set()
        self.lock = threading.Lock()
        self.total = len(bundles(pass_n, out, limit))

    def queue(self) -> list[pathlib.Path]:
        return [b for b in bundles(self.pass_n, self.out, self.limit)
                if b.name not in self.skipped]

    def record(self, row: dict) -> None:
        with self.lock:
            self.out.parent.mkdir(parents=True, exist_ok=True)
            with self.out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class Handler(http.server.BaseHTTPRequestHandler):
    state: State = None          # set in main

    def log_message(self, *a):   # noqa: D102 - the console is for the reviewer
        pass

    def send(self, body: str, code: int = 200, ctype: str = "text/html; charset=utf-8"):
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def go_next(self):
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def do_GET(self):            # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        st = self.state
        if path in ("/", "/index.html"):
            q = st.queue()
            if not q:
                return self.send(done_page(st.pass_n, st.out))
            n = st.total - len(q) + 1
            return self.send(page(q[0], st.pass_n, n, st.total))
        if path.startswith("/skip/"):
            st.skipped.add(path[len("/skip/"):])
            return self.go_next()
        if path.startswith("/r/"):
            parts = [p for p in path[len("/r/"):].split("/") if p]
            if len(parts) == 2 and parts[1].endswith(".png"):
                run, name = parts
                # Resolve and confirm the file really sits inside that bundle.
                target = (EVIDENCE / run / name).resolve()
                base = (EVIDENCE / run).resolve()
                if base.is_dir() and target.is_file() and target.parent == base:
                    raw = target.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    return self.wfile.write(raw)
            return self.send("<p>not found</p>", 404)
        return self.send("<p>not found</p>", 404)

    def do_POST(self):           # noqa: N802
        if urllib.parse.urlparse(self.path).path != "/verdict":
            return self.send("<p>not found</p>", 404)
        n = int(self.headers.get("Content-Length", 0))
        form = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
        get = lambda k, d="": form.get(k, [d])[0]          # noqa: E731
        verdict = get("verdict")
        if verdict not in VERDICTS:
            return self.send("<p>no verdict</p>", 400)
        evidence = [ln.strip() for ln in get("evidence").splitlines() if ln.strip()]
        row = {"run_id": get("run_id"),
               "pass": int(get("pass", "1")),
               "verdict": verdict,
               "evidence": evidence,
               "note": get("note").strip(),
               "saw_extra_evidence": get("opened") == "1",
               "judged_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        self.state.record(row)
        print(f"  {row['run_id']}  {verdict}"
              f"{'  (+screenshots)' if row['saw_extra_evidence'] else ''}")
        return self.go_next()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/human-verdicts.jsonl")
    ap.add_argument("--pass", dest="pass_n", type=int, default=1,
                    help="1 for the first judgment (T26), 2 for the re-judgment (T27)")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many runs")
    ap.add_argument("--port", type=int, default=8900)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--export", default="",
                    help="write the recorded judgments to one static page and stop")
    a = ap.parse_args()

    out = (ROOT / a.out) if not pathlib.Path(a.out).is_absolute() else pathlib.Path(a.out)
    if not EVIDENCE.is_dir() or not any(EVIDENCE.glob("*/trace.json")):
        raise SystemExit(
            f"No evidence bundles under {EVIDENCE}.\n"
            f"  Run the harness first: python -m harness.runner.runner --all --version V0")

    if a.export:
        every = sorted((p.parent for p in EVIDENCE.glob("*/trace.json")),
                       key=lambda b: order_key(b.name, a.pass_n))
        dest = pathlib.Path(a.export)
        dest = dest if dest.is_absolute() else ROOT / dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(export_page(every, out, a.pass_n), encoding="utf-8")
        n = len(recorded(out))
        print(f"{n} recorded judgment(s) -> {shown(dest)}")
        return 0

    Handler.state = State(a.pass_n, out, a.limit)
    if not Handler.state.total:
        print(f"Every bundle already has a pass-{a.pass_n} verdict in {a.out}.")
        return 0

    url = f"http://127.0.0.1:{a.port}/"
    print(f"T19 — human judgment form, pass {a.pass_n}")
    print(f"  {Handler.state.total} run(s) to judge, in a shuffled order")
    print(f"  writing to {shown(out)}")
    print(f"  {url}   (Ctrl-C to stop)\n")
    print("  Do not open data/run_manifest.jsonl, and do not run the model judge")
    print("  on these bundles until this pass is finished.\n")

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", a.port), Handler) as srv:
        if not a.no_browser:
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped. Re-run the same command to carry on where you left off.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
