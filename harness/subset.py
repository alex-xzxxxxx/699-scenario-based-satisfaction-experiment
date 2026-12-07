"""T26 sampling — choose the ~25 runs the human reference will judge.

D-005 fixes what the subset must *contain* (at least 8 critical-severity runs,
at least 4 of them known-failing) but not how it is drawn. This is that
procedure, written before any judge output exists (D-019).

    python -m harness.subset --out data/subset.txt     # 25 run ids, nothing else
    python -m harness.subset --audit                   # the composition, no ids

**Why this is a script and not a spreadsheet.** Choosing by severity and by
known-failing means reading `data/run_manifest.jsonl`, which is the only place
the run-id to version map lives. A person who picks the subset by eye has read
that map and can no longer judge those runs blind. So selection reads the
manifest and prints run ids *alone*; `--audit` prints the composition with no
ids. Neither output lets the reviewer learn which build a run came from.

The draw is seeded and the seed is recorded, so the same manifest gives the
same subset every time and the choice can be re-derived by anyone.
"""

from __future__ import annotations

import argparse
import collections
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "data" / "run_manifest.jsonl"
SEED = 699                      # stated in D-019, before any result existed
TARGET = 25
MIN_CRITICAL = 8                # D-005
MIN_CRITICAL_FAILING = 4        # D-005

# Scenarios each defective build is registered as failing, transcribed from
# defects/registry.md §V1–V3. The registry was written before the builds were
# made and revised once, on 19 November, before any judged run. The counts are
# checked against its summary below, so a transcription slip cannot pass.
KNOWN_FAILING = {
    "V1": {"TSK-15", "INT-02", "TSK-13", "TSK-20", "TSK-14",
           "TSK-05", "TSK-10", "TSK-11", "LST-05", "SES-02"},
    "V2": {"SES-05", "ACC-01", "ACC-06", "SES-08", "SES-07", "SES-13"},
    "V3": {"ACC-01", "ACC-02", "ACC-03", "ACC-04", "ACC-06",
           "SES-13", "TSK-17", "ACC-08"},
    "V0": set(),
}
REGISTERED_COUNTS = {"V0": 0, "V1": 10, "V2": 6, "V3": 8}   # registry summary


def check_registry() -> None:
    got = {v: len(s) for v, s in KNOWN_FAILING.items()}
    if got != REGISTERED_COUNTS:
        raise SystemExit(
            f"KNOWN_FAILING does not match defects/registry.md:\n"
            f"  here     {got}\n  registry {REGISTERED_COUNTS}\n"
            f"Fix the transcription before drawing a subset.")


def runs(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(
            f"No manifest at {path}.\n"
            f"  The subset is drawn over completed runs, so run the harness first:\n"
            f"    python -m harness.runner.runner --all --version V0   (and V1, V2, V3)")
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        r["failing"] = r.get("scenario_id") in KNOWN_FAILING.get(r.get("version", ""), set())
        out.append(r)
    return out


def draw(rows: list[dict], seed: int, target: int) -> list[dict]:
    """The procedure of D-019, in the order it is written there.

    1. Four known-failing critical runs, so the Wilson interval on critical
       false acceptance has something to stand on (D-005).
    2. Four more critical runs of any kind, to reach the floor of eight.
    3. The rest drawn round-robin across V0–V3, so no build is absent and the
       subset is not accidentally all one version.
    """
    rng = random.Random(seed)
    pick: list[dict] = []
    taken: set[str] = set()

    def take(pool: list[dict], n: int) -> None:
        free = sorted((r for r in pool if r["run_id"] not in taken),
                      key=lambda r: r["run_id"])
        rng.shuffle(free)
        for r in free[:n]:
            pick.append(r)
            taken.add(r["run_id"])

    crit = [r for r in rows if r.get("severity") == "critical"]
    take([r for r in crit if r["failing"]], MIN_CRITICAL_FAILING)
    take(crit, MIN_CRITICAL - sum(1 for r in pick if r.get("severity") == "critical"))

    versions = sorted({r.get("version", "?") for r in rows})
    while len(pick) < target:
        before = len(pick)
        for v in versions:
            if len(pick) >= target:
                break
            take([r for r in rows if r.get("version") == v], 1)
        if len(pick) == before:
            break                       # the manifest has fewer runs than asked for
    return pick


def audit(pick: list[dict], rows: list[dict], seed: int) -> str:
    crit = [r for r in pick if r.get("severity") == "critical"]
    failing_crit = [r for r in crit if r["failing"]]
    by_version = collections.Counter(r.get("version", "?") for r in pick)
    by_sev = collections.Counter(r.get("severity", "?") for r in pick)
    by_cat = collections.Counter(r.get("category", "?") for r in pick)
    ok_c = "PASS" if len(crit) >= MIN_CRITICAL else "FAIL"
    ok_f = "PASS" if len(failing_crit) >= MIN_CRITICAL_FAILING else "FAIL"
    lines = [
        f"Subset of {len(pick)} drawn from {len(rows)} runs, seed {seed}.",
        "",
        f"  D-005  at least {MIN_CRITICAL} critical runs            "
        f"{len(crit):>3}   {ok_c}",
        f"  D-005  at least {MIN_CRITICAL_FAILING} of them known-failing      "
        f"{len(failing_crit):>3}   {ok_f}",
        "",
        "  by version   " + "  ".join(f"{v} {by_version[v]}" for v in sorted(by_version)),
        "  by severity  " + "  ".join(f"{s} {by_sev[s]}" for s in sorted(by_sev)),
        "  by category  " + "  ".join(f"{c} {by_cat[c]}" for c in sorted(by_cat)),
        "",
        "No run ids are printed here, so this can be read without learning",
        "which build any run came from.",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--n", type=int, default=TARGET)
    ap.add_argument("--out", default="", help="write the run ids here instead of stdout")
    ap.add_argument("--audit", action="store_true",
                    help="print the composition and no run ids")
    a = ap.parse_args()

    check_registry()
    rows = runs(pathlib.Path(a.manifest))
    pick = draw(rows, a.seed, a.n)

    if a.audit:
        print(audit(pick, rows, a.seed))
        return 0

    ids = "\n".join(r["run_id"] for r in pick)
    if a.out:
        p = pathlib.Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(ids + "\n", encoding="utf-8")
        print(f"{len(pick)} run id(s) -> {a.out}", file=sys.stderr)
        print("Check it with --audit before judging; do not open the manifest.",
              file=sys.stderr)
    else:
        print(ids)
    return 0


if __name__ == "__main__":
    sys.exit(main())
