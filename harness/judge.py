"""T18/T25 — the LLM judge.

Reads one evidence bundle, asks the judge model whether the scenario was
satisfied, and records the verdict. The judge sees the bundle and nothing
else: no version, no file paths, no other run (D-009, blinding).

    python -m harness.judge --bundle evidence/<run_id>          # one run
    python -m harness.judge --all --out data/verdicts.jsonl     # every bundle
    python -m harness.judge --all --out data/verdicts.jsonl --judgment 2
    python -m harness.judge --bundle evidence/<id> --dry-run    # build the
                                                                # prompt, no call

With `--out`, the run is resumable (D-011, D-017): a bundle that already has a
usable verdict at this `--judgment` index is skipped, a recorded failure is
attempted again, and an unrecoverable failure stops the run and reports how
far it reached. Re-running the same command continues from there. `--redo`
judges everything regardless.

The prompt is logs/prompts/P-003.txt and is frozen at M5. This module never
edits it, and never decides anything itself — it asks, parses and records.

Needs GEMINI_API_KEY in the environment or in .env. The key is never written
to a file, a log or a verdict record.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROMPT = ROOT / "logs" / "prompts" / "P-003.txt"
MODEL = "gemini-3.6-flash"          # D-010; a different modelVersion halts the run
ENDPOINT = ("https://generativelanguage.googleapis.com/v1beta/models/"
            f"{MODEL}:generateContent")

RETRYABLE = {429: "quota", 503: "overloaded"}   # D-011
MAX_TRIES = 5
BACKOFF = (5, 15, 45, 120)      # D-017; 185 s across the four waits
VERDICTS = {"satisfied", "not_satisfied", "uncertain"}


class Unrecoverable(RuntimeError):
    """A failure that will not clear by trying the next bundle.

    Quota that does not lift, a sustained overload, or no response at all.
    D-011 point 3 requires the run to stop cleanly and report how far it
    reached, rather than spending the remaining calls on failures.
    """


def read_text_any(path: pathlib.Path) -> str:
    """PowerShell writes UTF-16; tolerate it (W02).

    The `utf-16` codec consumes the byte-order mark; `utf-16-le` does not and
    leaves a U+FEFF at the front of the text, which is invisible and breaks
    the first line of whatever reads it — a `.env` whose first line then no
    longer starts with GEMINI_API_KEY, a JSONL whose first row no longer
    parses. That was this function's behaviour until 3 December (D-017).

    A file saved as UTF-16 with no mark decodes as UTF-8 without error,
    because NUL is valid UTF-8, so it is detected by the NUL bytes instead.
    """
    raw = path.read_bytes()
    for bom, enc in ((b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"),
                     (b"\xef\xbb\xbf", "utf-8-sig")):
        if raw.startswith(bom):
            return raw.decode(enc)
    if b"\x00" in raw[:64]:
        return raw.decode("utf-16-be" if raw[0] == 0 else "utf-16-le")
    return raw.decode("utf-8")


def api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    env = ROOT / ".env"
    if env.exists():
        for line in read_text_any(env).splitlines():
            if line.strip().startswith("GEMINI_API_KEY"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("GEMINI_API_KEY is not set, in the environment or in .env.")


def build_prompt(bundle: pathlib.Path) -> str:
    """The scenario and the trace, in the frozen prompt's two slots."""
    trace = json.loads((bundle / "trace.json").read_text(encoding="utf-8"))
    sc = trace["scenario"]
    scenario = "\n".join([
        f"Scenario {sc['id']}",
        f"Category: {sc['category']}   Severity: {sc['severity']}",
        f"Requirements: {sc['requirements']}",
        "",
        f"Preconditions: {sc['preconditions']}",
        f"User action: {sc['user_action']}",
        f"Expected behaviour: {sc['expected_behaviour']}",
        f"Expected evidence: {sc['expected_evidence']}",
    ])
    # The Markdown rendering of the same trace is what a person reads (D-009);
    # the judge is given the JSON, so that both judges work from one artefact.
    seen = {k: v for k, v in trace.items() if k != "scenario"}
    # D-014 put an allowlist of response headers in network.jsonl so that SES-13
    # and the R28 defect could be judged at all. Until 3 December that file was
    # never sent: build_prompt passed trace.json alone, so the evidence D-014
    # exists to provide did not reach the judge (D-018).
    net = bundle / "network.jsonl"
    if net.exists():
        rows = []
        for line in read_text_any(net).splitlines():
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue        # a truncated last line, not evidence
        if rows:
            seen["network"] = rows
    body = json.dumps(seen, indent=1, ensure_ascii=False)
    tpl = read_text_any(PROMPT)
    return tpl.replace("{SCENARIO}", scenario).replace("{TRACE}", body)


def parse_verdict(text: str) -> dict:
    """Pull the JSON object out of the reply. Raises if it is not usable."""
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-z]*\n|\n```$", "", s, flags=re.M).strip()
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the reply")
    obj = json.loads(s[start:end + 1])
    v = str(obj.get("verdict", "")).strip().lower()
    if v not in VERDICTS:
        raise ValueError(f"verdict {v!r} is not one of {sorted(VERDICTS)}")
    obj["verdict"] = v
    if not isinstance(obj.get("evidence"), list) or not obj["evidence"]:
        raise ValueError("evidence must be a non-empty list")
    return obj


def ask(prompt: str, key: str) -> tuple[dict, str]:
    """One judged run. Returns (parsed verdict, the modelVersion served)."""
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }).encode("utf-8")
    last = ""
    for attempt in range(1, MAX_TRIES + 1):
        req = urllib.request.Request(
            ENDPOINT, data=payload,
            headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # HTTPError subclasses URLError, so this clause must stay above the
            # transport one below or it will never be reached.
            if e.code not in RETRYABLE:
                raise
            if attempt == MAX_TRIES:
                raise Unrecoverable(
                    f"{RETRYABLE[e.code]} ({e.code}) after {MAX_TRIES} attempts") from e
            wait = BACKOFF[attempt - 1]
            print(f"  {RETRYABLE[e.code]} ({e.code}); retrying in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
            continue
        except (TimeoutError, urllib.error.URLError) as e:
            # D-017: the call never reached a status. Retried like a 503; before
            # D-017 this escaped the loop on the first occurrence and cost a
            # verdict that a second attempt would have returned.
            if attempt == MAX_TRIES:
                raise Unrecoverable(
                    f"no response after {MAX_TRIES} attempts ({type(e).__name__})") from e
            wait = BACKOFF[attempt - 1]
            print(f"  no response ({type(e).__name__}); retrying in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
            continue
        served = body.get("modelVersion", "")
        if served and served != MODEL:
            raise SystemExit(
                f"halting: asked for {MODEL}, served {served}. D-011 requires "
                "the model version to be constant across a run.")
        last = body["candidates"][0]["content"]["parts"][0]["text"]
        return parse_verdict(last), served
    raise RuntimeError(f"gave up after {MAX_TRIES} attempts; last reply: {last[:200]}")


def already_done(path: str, judgment: int) -> set[str]:
    """Run ids in `path` that already carry a usable verdict at this index.

    D-011 point 1: the cache is keyed by run id *and* judgment index, because
    each run is judged three times (C03). A row with `verdict: null` is a
    recorded failure, not completed work, so it is not in this set and will be
    attempted again.
    """
    p = pathlib.Path(path)
    if not path or not p.exists():
        return set()
    done = set()
    for line in read_text_any(p).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue        # a half-written line from an interrupted run
        if r.get("verdict") in VERDICTS and int(r.get("judgment", 1)) == judgment:
            done.add(r.get("run_id"))
    return done


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", help="one evidence bundle directory")
    ap.add_argument("--all", action="store_true", help="every bundle under evidence/")
    ap.add_argument("--out", default="", help="append verdicts as JSONL")
    ap.add_argument("--judgment", type=int, default=1,
                    help="which of the three judgments this pass is (1, 2 or 3)")
    ap.add_argument("--redo", action="store_true",
                    help="judge again even where a usable verdict exists")
    ap.add_argument("--dry-run", action="store_true",
                    help="build the prompt and print it; make no call")
    a = ap.parse_args()

    if a.bundle:
        bundles = [pathlib.Path(a.bundle)]
    elif a.all:
        bundles = sorted(p.parent for p in (ROOT / "evidence").glob("*/trace.json"))
    else:
        return ap.print_usage() or 2

    if a.dry_run:
        print(build_prompt(bundles[0]))
        return 0

    done = set() if a.redo else already_done(a.out, a.judgment)
    todo = [b for b in bundles if b.name not in done]
    if done:
        print(f"resuming judgment {a.judgment}: {len(done)} already done, "
              f"{len(todo)} to go", file=sys.stderr)

    key = api_key()
    out = open(a.out, "a", encoding="utf-8") if a.out else None
    judged = 0
    stopped = ""
    try:
        for b in todo:
            prompt = build_prompt(b)
            try:
                verdict, served = ask(prompt, key)
                row = {"run_id": b.name, "judgment": a.judgment,
                       "verdict": verdict["verdict"],
                       "evidence": verdict.get("evidence", []),
                       "reason": verdict.get("reason", ""), "model_version": served}
            except Unrecoverable as exc:
                # D-011 point 3: stop the run rather than spending the rest of
                # the quota on calls that will fail the same way.
                row = {"run_id": b.name, "judgment": a.judgment, "verdict": None,
                       "error": f"{type(exc).__name__}: {exc}"}
                stopped = str(exc)
            except Exception as exc:  # noqa: BLE001
                # A run with no usable verdict is excluded and counted, never
                # read as satisfied (D-015). This one is specific to the
                # bundle, so the run carries on.
                row = {"run_id": b.name, "judgment": a.judgment, "verdict": None,
                       "error": f"{type(exc).__name__}: {exc}"}
            print(f"{b.name}  {row.get('verdict') or 'NO VERDICT'}")
            if out:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
            judged += row.get("verdict") is not None
            if stopped:
                break
    finally:
        if out:
            out.close()

    if stopped:
        left = len(todo) - judged
        print(f"\nStopped: {stopped}.\n"
              f"  {judged} judged this pass, {left} still to do.\n"
              f"  Run the same command again later; completed work is skipped.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
