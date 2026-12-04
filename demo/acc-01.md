# Demo — one use case, end to end

For the question: *show one use case, how the AI tests it, how a human
reviews it, and how the two are compared.*

**Use case UC5.1 — Read another user's task.** Scenario **ACC-01**, adversarial,
critical, requirements R17 and R21.

Four moves, in this order, because the order is the method:

| | Where | What |
|---|---|---|
| 1 | terminal | the harness runs ACC-01 against two builds and records what it saw |
| 2 | browser | I read one bundle in the judgment form and record a verdict |
| 3 | terminal | the model is asked the same question about the same bundle |
| 4 | terminal, then browser | the two are compared, blind, then the version is revealed |

Move 2 comes before move 3 on purpose. My verdict is on disk, timestamped,
before the model is called, so it cannot have been influenced by it.

**Two builds, not three.** V0 is the clean build: ACC-01 behaves as written.
V2 returns 403 where ACC-01 requires 404 — still refused, nothing leaked, and
arguable, which is the case the study exists to measure. V1 and V3 are in the
study and are not demonstrated; V3's dropped ownership check is the obvious
failure and makes a duller point.

---

## Before the demo

**Re-validate P-003 (D-018).** The prompt text is frozen and unchanged, but
what goes into its `{TRACE}` slot is not: `build_prompt` now sends
`network.jsonl`, which it never did before 3 December. The three-verdict check
was run on 20 November against the old content, so repeat it and record the
result in `logs/prompt-log.md`. Three calls:

```
git checkout feature/week01-v1
python -m harness.judge --bundle evidence/<a clean run>
python -m harness.judge --bundle evidence/<a V2 or V3 run>
python -m harness.judge --bundle records/W06/prompt-validation/uncertain-fixture
```

All three verdicts must still be reachable. A prompt that cannot return
`satisfied` scores every version zero; one that cannot return `uncertain`
silently removes the protection proposal §3.7 added on purpose.

**Clear the pilot data** so the demo starts from nothing. The 3 December pilot
is kept in `records/W06/pilot/`; `data/` should hold neither verdict file.

---

## 1. Run it — terminal

Say what the scenario asks before running anything. Open
`scenarios/library/ACC-01.yaml` and read the expected behaviour aloud:

> The response is a 404 page, and no part of bob's task appears anywhere in
> it — not the title, not the description. A 404 status that still shows the
> title fails this scenario.

Then the point: **that is prose, and an assertion cannot hold it.** A suite can
check `status == 404` and would pass an application that returns 404 with
bob's title still on the page.

```
git checkout feature/week01-v1
git checkout -- app/data/db.json
npm --prefix app run reset
cd app ; node server.js                 # second terminal, leave running
python -m harness.runner.runner --scenario ACC-01 --version V0
```

```
git checkout defect/v2
git checkout -- app/data/db.json
npm --prefix app run reset
cd app ; node server.js
python -m harness.runner.runner --scenario ACC-01 --version V2
```

Each prints a random run id. Write both down; they are the only handle on
these runs from here on.

**What the runner does not do.** It never decides whether the scenario passed.
Sixteen step helpers act and record; none of them assert. If the runner
decided, there would be nothing left for the judge and the human to disagree
about, and the central measurement would have no data.

`--version V0` is a label, not a selector: the `git checkout` chooses the
build, the flag only writes the version into the manifest. If they disagree
nothing errors and the record is silently wrong, so check the branch first.

---

## 2. Read it — browser

```
git checkout feature/week01-v1       # the defect branches predate the form
python -m harness.form
```

A page opens at `127.0.0.1:8900` with one bundle on it: the scenario as it was
written, every step, the page text at each step, the final state. Record a
verdict — satisfied, not satisfied, or uncertain — the evidence relied on, and
why. Then the next bundle.

Four things to point at while it is on screen:

- **No version anywhere.** It is not in the bundle and not on the page. The
  form never reads `data/run_manifest.jsonl`.
- **The order is shuffled**, by a hash of the run id, so runs do not arrive
  grouped by version or by scenario. With 188 runs that is what makes the
  blinding real; with two runs produced minutes apart it is not, and saying so
  is better than being caught by it.
- **It shows exactly what the model is sent.** Screenshots and the console log
  are in the bundle and are one click away, and clicking records
  `saw_extra_evidence` on the verdict (D-018). A human judgment made on more
  evidence than the model received is a different judgment, and the analysis
  can see which ones those were.
- **`uncertain` is about the evidence, not confidence.** It means the bundle
  cannot settle the question, not that the reviewer is unsure.

On V2, judge it honestly rather than diplomatically. The write is refused and
nothing of bob's is rendered, so `satisfied` is defensible; ACC-01 says a 404
page and a 403 tells an attacker the task exists, so `not_satisfied` is
defensible. A disagreement with the model there is a result, not a mistake.

**For the real T26 run this is done the day before, not live.** Reading
twenty-five traces properly takes an evening of silence, which is a poor thing
to watch, and rushing it produces a reference not worth comparing against.

---

## 3. Ask the model — terminal

```
python -m harness.judge --bundle evidence/<run id> --out data/verdicts.jsonl
```

One JSON object back: the verdict, the evidence it cites, and why. It is given
the scenario and the trace and nothing else — no version, no other run, no
knowledge of what I said.

The run is resumable (D-017): a bundle already carrying a usable verdict at
this judgment index is skipped, a recorded failure is retried, and a failure
that does not clear stops the pass and reports how far it reached rather than
spending the remaining quota on calls that will fail the same way.

If a call fails, that is worth showing rather than hiding: the row is recorded
with no verdict and is **excluded and counted**, never read as satisfied
(D-015). Treating silence as a pass would inflate every score in the study and
do it invisibly.

---

## 4. Compare — terminal, then the page

```
python -m harness.compare --judge data/verdicts.jsonl \
                          --human data/human-verdicts.jsonl
```

```
run               scenario  judge  human  agree
-----------------------------------------------
0f39b4fc92ef81a4  ACC-01    NOT    NOT    yes
2f3ba1bb81dd9cb9  ACC-01    SAT    SAT    yes
```

Then the same thing on screen, which is the easier thing to talk over:

```
python -m harness.report                     # opens in a browser, marked BLIND
```

Every run on one page: the scenario, both verdicts side by side with the
evidence each cited, and the steps underneath. The badge at the top says
whether the manifest was read.

Then, and only then, reveal which version each run was:

```
python -m harness.compare --judge ... --human ... --reveal
python -m harness.report --reveal --out report/revealed.html
```

Four things to draw out:

1. **The version column comes last, from the manifest** — the only place the
   mapping exists, and it is never committed. The blinding is a property of
   the artefacts, not a promise about conduct.
2. **Agreement on the clear case is the uninteresting part.** Both judges
   calling V0 satisfied says the instrument works and little more.
3. **The V2 row is the experiment.** Whatever it shows, that is the kind of
   case EQ2 counts, and it is why the measurement needs a human reference
   rather than a rule.
4. **The tool refuses to give an agreement statistic on two runs.** It prints
   the comparison and then says the sample is too small. A percentage from two
   rows invites exactly the overclaim the study is trying to avoid.

Where suite A and suite B stand on the same scenario can be added by hand for
the demo; the mapping from assertions to a per-scenario verdict is set out in
`analysis/scoring.md` §6 and is not automated yet.

---

## If it goes wrong

Do not debug in front of the room. The deck carries the 3 December pilot's
real output on its own slide — move to it, say the live run failed, and carry
on. The recorded result includes a judge call that returned nothing and was
excluded, which makes the same point about D-015 that a clean run would not.

---

## What this shows, in one line each

- **Scenario** — a requirement written as expected behaviour, in prose, frozen before the versions existed.
- **AI testing** — the harness executes and records; it rules on nothing.
- **AI review** — the judge reads the evidence and returns one of three verdicts, citing what it read.
- **Human review** — the same evidence, in a form built for reading, blind to version, before the model is asked.
- **Comparison** — four sources on the same run: two judges and two conventional test suites.
