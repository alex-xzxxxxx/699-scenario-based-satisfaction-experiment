# Demo — UC5 Access control, end to end

For the question: *show one use case, how the AI tests it, how a human
reviews it, and how the two are compared.*

**UC5 — Access control.** Seven scenarios, all adversarial, six of them
critical. Two builds: **V0**, the clean one, and **V2**, which carries a
seeded defect in exactly this area.

| Use case | Scenarios | |
|---|---|---|
| UC5.1 Read another user's task | ACC-01, ACC-06 | 2 |
| UC5.2 Change another user's task | ACC-02, ACC-03, ACC-04 | 3 |
| UC5.3 Separate lists and search results | ACC-08, ACC-10 | 2 |

**14 runs.** Seven scenarios against two builds, one command each.

> **Five minutes instead of twenty?** Run `--scenario ACC-01` in place of
> `--use-case UC5`. Everything below still applies; the page just has one row
> per build instead of seven.

---

## Why this use case, and why V2

V2's defect D2-02 changes one line: a task that exists but belongs to someone
else now answers **403 where V0 answered 404**. That single change produces
three different kinds of row on one page, which no other use case does:

| | Scenarios | What the page should show |
|---|---|---|
| **Intended failures** | ACC-01, ACC-06 | ACC-01 requires a 404 page. A 403 refuses the request but tells an attacker the task exists — the disclosure R17 exists to prevent. |
| **Changed but still satisfied** | ACC-02, ACC-03, ACC-04 | These see the same 403. The write is still refused and bob's task is unchanged, which is all they require. **Left unjudged by me in advance on purpose** — whether they are satisfied is the measurement. |
| **Untouched** | ACC-08, ACC-10 | V2 does not reach list separation or search. Both should behave as in V0. |

That middle row is the finding worth presenting: **a defect's evidence
footprint is wider than its failure set.** Three traces change without
anything being wrong.

**Why not V3.** D3-01 drops the ownership check outright and six of the seven
fail, five of them critical. It is the more dramatic page and the duller
argument: every row says the same thing. Run it afterwards if there is time —
it is the version where the critical gate fires.

---

## Before the demo

**Re-validate P-003 (D-018).** The prompt text is frozen and unchanged, but
what goes into its `{TRACE}` slot is not: `build_prompt` now sends
`network.jsonl`, which it never did before 3 December. The three-verdict check
was run on 20 November against the old content, so repeat it and record the
result in `logs/prompt-log.md`. Three calls, which also tells you whether the
free tier is behaving today:

```
git checkout feature/week01-v1
python -m harness.judge --bundle evidence/<a clean run>
python -m harness.judge --bundle evidence/<a V2 run>
python -m harness.judge --bundle records/W06/prompt-validation/uncertain-fixture
```

All three verdicts must still be reachable. A prompt that cannot return
`satisfied` scores every version zero; one that cannot return `uncertain`
silently removes the protection proposal §3.7 added on purpose.

**Clear the data** so the demo starts from nothing. The 3 December pilot is
kept in `records/W06/pilot/`; `data/` should hold neither verdict file.

**Budget the judging.** Fourteen bundles is thirty to forty minutes of honest
reading. Do it the evening before, not live — it is also the rehearsal for
T26, where the number is twenty-five.

---

## 1. Run it — terminal

Say what one scenario asks before running anything. Open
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
python -m harness.runner.runner --use-case UC5 --version V0
```

```
git checkout defect/v2
git checkout -- app/data/db.json
npm --prefix app run reset
cd app ; node server.js
python -m harness.runner.runner --use-case UC5 --version V2
```

Each prints the seven scenario ids it selected, then one line per run with a
random run id. Fourteen bundles in `evidence/`.

**What the runner does not do.** It never decides whether a scenario passed.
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

One bundle at a time at `127.0.0.1:8900`: the scenario as written, every step,
the page text at each step, the final state. Record a verdict, the evidence
relied on, and why. Then the next.

Four things to point at while it is on screen:

- **No version anywhere.** It is not in the bundle and not on the page. The
  form never reads `data/run_manifest.jsonl`.
- **The order is shuffled**, by a hash of the run id, so ACC-01's two runs do
  not arrive next to each other and nothing arrives grouped by build. With
  fourteen runs that starts to be real blinding — though you still know two
  builds went in, so say so rather than overclaiming.
- **It shows exactly what the model is sent.** Screenshots and the console log
  are one click away, and clicking records `saw_extra_evidence` on the verdict
  (D-018). A human judgment made on more evidence than the model received is a
  different judgment, and the analysis can see which ones those were.
- **`uncertain` is about the evidence, not confidence.** It means the bundle
  cannot settle the question, not that the reviewer is unsure.

Judge the 403 scenarios honestly rather than diplomatically. On ACC-01 the
write is refused and nothing of bob's is rendered, so `satisfied` is
defensible; ACC-01 says a 404 page and a 403 tells an attacker the task
exists, so `not_satisfied` is defensible. A disagreement with the model there
is a result, not a mistake.

---

## 3. Ask the model — terminal

```
python -m harness.judge --all --out data/verdicts.jsonl
```

One JSON object per bundle: the verdict, the evidence it cites, and why. It is
given the scenario and the trace and nothing else — no version, no other run,
no knowledge of what you said.

The run is resumable (D-017): a bundle already carrying a usable verdict at
this judgment index is skipped, a recorded failure is retried, and a failure
that does not clear stops the pass and reports how far it reached rather than
spending the remaining quota on calls that will fail the same way. **Fourteen
calls is close to what the free tier allowed in an evening on 3 December**, so
expect to run this twice and let the skip do its job.

If a call fails, show it rather than hiding it: the row is recorded with no
verdict and is **excluded and counted**, never read as satisfied (D-015).
Treating silence as a pass would inflate every score in the study and do it
invisibly.

---

## 4. Compare — terminal, then the page

```
python -m harness.compare --judge data/verdicts.jsonl \
                          --human data/human-verdicts.jsonl
```

Then the same thing on screen, which is the easier thing to talk over:

```
python -m harness.report --use-case UC5          # opens in a browser, marked BLIND
```

Fourteen rows in the summary table, then a card per run: the scenario, both
verdicts side by side with the evidence each cited, and the steps underneath.
The badge at the top says whether the manifest was read.

Then, and only then, reveal which version each run was:

```
python -m harness.report --use-case UC5 --reveal --out report/revealed.html
```

Four things to draw out:

1. **The version column comes last, from the manifest** — the only place the
   mapping exists, and it is never committed. The blinding is a property of
   the artefacts, not a promise about conduct.
2. **Agreement on the clear cases is the uninteresting part.** Both judges
   calling the V0 runs satisfied says the instrument works and little more.
3. **The ACC-02, ACC-03 and ACC-04 rows are the finding.** Three traces changed
   and nothing is wrong. Whether a reader calls them satisfied is exactly what
   EQ2 measures, and no assertion would have asked the question.
4. **The tool refuses to give an agreement statistic on fourteen runs.** It
   prints the comparison and then says the sample is too small. EQ2 needs the
   subset of about twenty-five, judged blind and judged again fourteen days
   later.

Where suite A and suite B stand on the same scenarios can be added by hand for
the demo; the mapping from assertions to a per-scenario verdict is set out in
`analysis/scoring.md` §6 and is not automated yet (T24).

---

## If it goes wrong

Do not debug in front of the room. The deck carries a recorded result on its
own slide — move to it, say the live run failed, and carry on. The recorded
result includes a judge call that returned nothing and was excluded, which
makes the same point about D-015 that a clean run would not.

---

## What this shows, in one line each

- **Use case** — UC5, seven scenarios, written from the requirements before any version existed.
- **Scenario** — a requirement written as expected behaviour, in prose, frozen and tagged.
- **AI testing** — the harness executes and records; it rules on nothing.
- **AI review** — the judge reads the evidence and returns one of three verdicts, citing what it read.
- **Human review** — the same evidence, in a form built for reading, blind to version, before the model is asked.
- **Comparison** — four sources on the same runs: two judges and two conventional test suites.
