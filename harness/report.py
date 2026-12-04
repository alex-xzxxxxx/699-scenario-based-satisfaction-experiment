"""A readable report of what was run and how it was judged.

Builds one self-contained HTML page from the evidence bundles and whatever
verdict files exist, and opens it. Nothing here computes a score: it shows
each source's verdict side by side and whether they agree, which is what T27
compares and what a person can actually read. The scoring engine is T20.

    python -m harness.report                      # everything judged so far
    python -m harness.report --scenario ACC-01    # one scenario
    python -m harness.report --reveal             # add the version column
    python -m harness.report --no-browser

Like `harness.compare`, it reads `data/run_manifest.jsonl` **only** with
`--reveal`, and says on the page which of the two it did. Screenshots are
linked relative to the page, so keep it inside the repository.
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import sys
import time
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
VERDICTS = ("satisfied", "not_satisfied", "uncertain")
SHORT = {"satisfied": "SAT", "not_satisfied": "NOT", "uncertain": "UNC"}
LONG = {"satisfied": "Satisfied", "not_satisfied": "Not satisfied",
        "uncertain": "Uncertain"}
# The bundle does not carry the use case, and adding it would change what the
# judge is told about the scenario. The prefix is fixed and says the same thing.
AREA = {"REG": "UC1", "SES": "UC2", "TSK": "UC3",
        "LST": "UC4", "ACC": "UC5", "INT": "cross"}

try:
    from harness.judge import read_text_any
except Exception:  # noqa: BLE001 - keep this module runnable on its own
    def read_text_any(path: pathlib.Path) -> str:
        raw = path.read_bytes()
        for bom, enc in ((b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"),
                         (b"\xef\xbb\xbf", "utf-8-sig")):
            if raw.startswith(bom):
                return raw.decode(enc)
        if b"\x00" in raw[:64]:
            return raw.decode("utf-16-be" if raw[0] == 0 else "utf-16-le")
        return raw.decode("utf-8")


def esc(v) -> str:
    return html.escape(str(v), quote=True)


def rows(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in read_text_any(path).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def by_run(path: pathlib.Path) -> dict[str, list[dict]]:
    """All rows for a run, oldest first. A re-judgment does not erase the first."""
    got: dict[str, list[dict]] = {}
    for r in rows(path):
        got.setdefault(r.get("run_id", ""), []).append(r)
    return got


CSS = """
:root { --ink:#101828; --paper:#F7F7F4; --teal:#2A6558; --rust:#B04A15;
        --muted:#4A5568; --line:#D8D6CC; }
* { box-sizing:border-box }
body { margin:0; background:var(--paper); color:var(--ink);
       font:17px/1.55 -apple-system,"Segoe UI",system-ui,sans-serif }
.wrap { max-width:1180px; margin:0 auto; padding:30px 24px 80px }
header { border-bottom:3px solid var(--ink); padding-bottom:16px; margin-bottom:30px }
h1 { font-size:30px; margin:0 0 6px }
.sub { color:var(--muted); font-size:15px }
.badge { float:right; font:700 13px/1 "JetBrains Mono",Consolas,monospace;
         letter-spacing:1.5px; padding:8px 12px; border:2px solid var(--teal); color:var(--teal) }
.badge.rev { border-color:var(--rust); color:var(--rust) }
h2 { font-size:15px; letter-spacing:1.3px; text-transform:uppercase; color:var(--rust);
     font-family:"JetBrains Mono",Consolas,monospace; margin:38px 0 14px }
table { border-collapse:collapse; width:100%; background:#fff; font-size:16px }
th,td { text-align:left; padding:10px 12px; border-bottom:1px solid var(--line) }
th { font:700 13px/1 "JetBrains Mono",Consolas,monospace; letter-spacing:1px;
     color:var(--muted); text-transform:uppercase }
td.mono,.mono { font-family:"JetBrains Mono",Consolas,monospace; font-size:15px }
.v { font:700 14px/1 "JetBrains Mono",Consolas,monospace }
.v.satisfied { color:var(--teal) } .v.not_satisfied { color:var(--rust) }
.v.uncertain { color:#8A6D1F } .v.none { color:#8C8878 }
.yes { color:var(--teal); font-weight:700 } .no { color:var(--rust); font-weight:700 }
.exc { color:#8C8878 }
.card { background:#fff; border:1px solid var(--line); border-left:4px solid var(--teal);
        padding:20px 22px; margin-bottom:20px }
.card h3 { font-size:21px; margin:0 0 4px }
.card .who { color:var(--muted); font-size:14px; margin:0 0 14px;
             font-family:"JetBrains Mono",Consolas,monospace }
.expect { background:#FBF2EA; border-left:4px solid var(--rust); padding:12px 15px;
          margin-bottom:18px; font-size:17px }
.sources { display:grid; grid-template-columns:1fr 1fr; gap:16px }
.src { border:1px solid var(--line); padding:14px 16px }
.src h4 { margin:0 0 8px; font:700 13px/1 "JetBrains Mono",Consolas,monospace;
          letter-spacing:1px; color:var(--muted); text-transform:uppercase }
.src ul { margin:8px 0 0; padding-left:20px; font-size:15px; color:var(--muted) }
.src p.why { margin:8px 0 0; font-size:15px }
.pending { color:#8C8878; font-style:italic }
details { margin-top:16px; border-top:1px dashed var(--line); padding-top:12px }
summary { cursor:pointer; color:var(--rust); font-weight:600; font-size:15px }
.step { border-top:1px solid var(--line); padding:9px 0; font-size:15px }
.step:first-of-type { border-top:none }
.n { display:inline-block; min-width:28px; color:var(--rust); font-weight:700;
     font-family:"JetBrains Mono",Consolas,monospace }
.det { color:var(--muted) }
.text { margin:6px 0 0 28px; padding:8px 11px; background:#F2F0E9;
        border-left:3px solid var(--line); font-size:14px; white-space:pre-wrap }
.err { border-left-color:var(--rust); color:var(--rust) }
.shot { margin:12px 0 } .shot img { max-width:520px; border:1px solid var(--line) }
.shot p { font:13px "JetBrains Mono",Consolas,monospace; color:var(--muted); margin:0 0 4px }
.note { background:#fff; border-left:4px solid var(--ink); padding:14px 18px;
        margin-top:16px; font-size:16px }
footer { margin-top:44px; padding-top:16px; border-top:1px solid var(--line);
         color:var(--muted); font-size:14px }
"""


def verdict_cell(rs: list[dict]) -> str:
    if not rs:
        return '<span class="v none">—</span>'
    bits = []
    for r in rs:
        v = r.get("verdict")
        cls = v if v in VERDICTS else "none"
        tag = SHORT.get(v, "no verdict")
        idx = r.get("judgment") or r.get("pass")
        bits.append(f'<span class="v {cls}">{esc(tag)}</span>'
                    + (f'<span class="exc mono"> #{esc(idx)}</span>' if idx and len(rs) > 1 else ""))
    return " ".join(bits)


def source_block(title: str, rs: list[dict], absent: str) -> str:
    if not rs:
        return f'<div class="src"><h4>{esc(title)}</h4><p class="pending">{esc(absent)}</p></div>'
    out = [f'<div class="src"><h4>{esc(title)}</h4>']
    for r in rs:
        v = r.get("verdict")
        cls = v if v in VERDICTS else "none"
        out.append(f'<p><span class="v {cls}">{esc(LONG.get(v, "No verdict"))}</span>')
        if r.get("error"):
            out.append(f' <span class="exc mono">{esc(r["error"])[:120]}</span>')
        out.append("</p>")
        ev = r.get("evidence") or []
        if ev:
            out.append("<ul>" + "".join(f"<li>{esc(e)}</li>" for e in ev[:6]) + "</ul>")
        why = r.get("reason") or r.get("note")
        if why:
            out.append(f'<p class="why">{esc(why)}</p>')
        if r.get("saw_extra_evidence"):
            out.append('<p class="why exc">Screenshots or the console log were opened '
                       '— more than the model was given (D-018).</p>')
    out.append("</div>")
    return "".join(out)


def evidence_block(bundle: pathlib.Path, trace: dict) -> str:
    out = []
    for s in trace.get("steps", []):
        meta = []
        if s.get("url"):
            meta.append(f'url {esc(s["url"])}')
        if s.get("http_status") is not None:
            meta.append(f'status {esc(s["http_status"])}')
        line = (f'<div class="step"><span class="n">{esc(s.get("step"))}</span>'
                f'<b>{esc(s.get("action", ""))}</b> <span class="det">{esc(s.get("detail", ""))}</span>')
        if meta:
            line += f' <span class="det mono">· {" · ".join(meta)}</span>'
        for key, cls in (("visible_text", "text"), ("message", "text"), ("error", "text err")):
            if s.get(key):
                line += f'<div class="{cls}">{esc(s[key])}</div>'
        out.append(line + "</div>")
    shots = "".join(
        f'<div class="shot"><p>step {esc(s.get("step"))} · {esc(s["screenshot"])}</p>'
        f'<img src="../evidence/{esc(bundle.name)}/{esc(s["screenshot"])}" alt=""></div>'
        for s in trace.get("steps", []) if s.get("screenshot"))
    return (f'<details><summary>The evidence — {len(trace.get("steps", []))} steps</summary>'
            f'{"".join(out)}'
            f'<div class="text"><b>Final state.</b> {esc(trace.get("final_state", ""))}</div>'
            + (f'<details><summary>Screenshots</summary>{shots}</details>' if shots else "")
            + "</details>")


def build(bundles: list[pathlib.Path], judge: dict, human: dict,
          versions: dict, reveal: bool) -> str:
    head = ["<tr><th>Run</th><th>Scenario</th>"]
    if reveal:
        head.append("<th>Version</th>")
    head.append("<th>Human</th><th>Model</th><th>Agree</th></tr>")

    body, cards = [], []
    agree = counted = 0
    for b in bundles:
        trace = json.loads((b / "trace.json").read_text(encoding="utf-8"))
        sc = trace["scenario"]
        h, j = human.get(b.name, []), judge.get(b.name, [])
        hv = next((r["verdict"] for r in h if r.get("verdict") in VERDICTS), None)
        jv = next((r["verdict"] for r in j if r.get("verdict") in VERDICTS), None)
        usable = hv is not None and jv is not None
        same = usable and hv == jv
        if usable:
            counted += 1
            agree += same
        cell = (f'<span class="yes">yes</span>' if same else
                f'<span class="no">no</span>' if usable else
                f'<span class="exc">excluded</span>')
        row = [f'<tr><td class="mono">{esc(b.name)}</td><td>{esc(sc["id"])}</td>']
        if reveal:
            row.append(f'<td class="mono">{esc(versions.get(b.name, "?"))}</td>')
        row.append(f"<td>{verdict_cell(h)}</td><td>{verdict_cell(j)}</td><td>{cell}</td></tr>")
        body.append("".join(row))

        cards.append(
            f'<div class="card"><h3>{esc(sc["id"])} · {esc(sc["category"])} · {esc(sc["severity"])}</h3>'
            f'<p class="who">run {esc(b.name)}'
            + (f' · version {esc(versions.get(b.name, "?"))}' if reveal else " · version not shown")
            + f' · requirements {esc(sc["requirements"])}</p>'
            f'<div class="expect"><b>Expected behaviour.</b> {esc(sc["expected_behaviour"])}</div>'
            f'<div class="sources">'
            + source_block("Human reference", h, "Not judged yet — python -m harness.form")
            + source_block("LLM judge", j, "Not judged yet — python -m harness.judge")
            + "</div>" + evidence_block(b, trace) + "</div>")

    stat = (f"Agreement on the {counted} run(s) both sources judged usably: "
            f"<b>{agree}/{counted} = {agree / counted:.0%}</b>" if counted
            else "No run has a verdict from both sources yet.")
    small = ("<div class=\"note\"><b>Too few runs to be a result.</b> This page shows the "
             "comparison working, not a measurement. EQ2 needs the human subset of about 25, "
             "judged blind and judged again fourteen days later.</div>" if counted < 20 else "")

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Scenario evaluation report</title><style>{CSS}</style></head><body><div class="wrap">
<header><span class="badge{' rev' if reveal else ''}">{'VERSIONS REVEALED' if reveal else 'BLIND'}</span>
<h1>Scenario evaluation report</h1>
<p class="sub">{len(bundles)} run(s) · generated {esc(time.strftime('%Y-%m-%d %H:%M'))} ·
{'the run manifest was read for the version column' if reveal
 else 'the run manifest was not read; no version appears on this page'}</p></header>

<h2>Verdicts by run</h2>
<table>{"".join(head)}{"".join(body)}</table>
<p class="sub" style="margin-top:12px">{stat}</p>
{small}
<div class="note">A version is scored once <b>per judgment source</b> and the scores are never
blended (D-015). Four sources are planned: the human reference, the LLM judge, and test
suites A and B. The suites are run separately and the mapping from their assertions to a
per-scenario verdict is defined in <span class="mono">analysis/scoring.md</span> §6 and is
not automated yet, so they do not appear above.</div>

<h2>Run by run</h2>
{"".join(cards)}

<footer>Built by <span class="mono">python -m harness.report</span>. Screenshots are linked
from <span class="mono">evidence/</span>, so this page only renders inside the repository.
No score is computed here; that is T20.</footer>
</div></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="", help="only runs of this scenario id")
    ap.add_argument("--use-case", default="",
                    help="only runs of one area, e.g. UC5 (from the scenario id prefix)")
    ap.add_argument("--judge", default="data/verdicts.jsonl")
    ap.add_argument("--human", default="data/human-verdicts.jsonl")
    ap.add_argument("--manifest", default="data/run_manifest.jsonl")
    ap.add_argument("--reveal", action="store_true",
                    help="read the manifest and show which version each run was")
    ap.add_argument("--out", default="report/evaluation.html")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    found = sorted(p.parent for p in EVIDENCE.glob("*/trace.json"))
    if not found:
        raise SystemExit(
            f"No evidence bundles under {EVIDENCE}.\n"
            f"  Run the harness first: python -m harness.runner.runner --all --version V0")
    if a.scenario or a.use_case:
        keep = []
        for b in found:
            sc = json.loads((b / "trace.json").read_text(encoding="utf-8"))["scenario"]
            if a.scenario and sc["id"].lower() != a.scenario.lower():
                continue
            area = AREA.get(sc["id"].split("-")[0].upper(), "")
            if a.use_case and area.upper() != a.use_case.strip().upper():
                continue
            keep.append(b)
        if not keep:
            raise SystemExit(
                f"No bundle for {a.scenario or a.use_case}. "
                f"Run it first, then build the report.")
        found = keep

    versions = {}
    if a.reveal:
        for r in rows(ROOT / a.manifest):
            versions[r.get("run_id", "")] = r.get("version", "?")

    page = build(found, by_run(ROOT / a.judge), by_run(ROOT / a.human), versions, a.reveal)
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"{len(found)} run(s) -> {out.relative_to(ROOT).as_posix()}"
          f"{'  (versions revealed)' if a.reveal else '  (blind)'}")
    if not a.no_browser:
        webbrowser.open(out.as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
