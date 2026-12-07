# Demos

Scripts for showing this project working, to a supervisor, a class, or anyone
who asks what it actually does. Kept here rather than under `records/` because
a weekly record is a dated archive and these are meant to be run again.

| Script | Covers | Shows | Runs in |
|---|---|---|---|
| [`uc5-access-control.md`](uc5-access-control.md) | UC5, 7 scenarios, V0 and V2 | the whole pipeline on a full use case: intended failures, changed-but-satisfied traces, and untouched ones | 15–20 min |
| the same, `--scenario ACC-01` | one scenario, V0 and V2 | the same argument, one row per build | 5 min |

The judging is not in those times: fourteen bundles is thirty to forty minutes
of honest reading, and it is done the evening before, not live.

---

## The shape every demo of this project takes

Four moves, and **the order is the method** rather than a convenience:

| | Where | What |
|---|---|---|
| 1 | terminal | the harness runs the scenario against two builds and records what it saw |
| 2 | browser | a person reads one bundle in the judgment form and records a verdict |
| 3 | terminal | the model is asked the same question about the same bundle |
| 4 | terminal, then browser | the two are compared, blind, and only then is the version revealed |

Showing the judging itself, rather than only its output:

```
python -m harness.form --export report/judgments.html
```

writes one static page holding every verdict already recorded — the scenario, the
steps, and the form as it stood when each was submitted, with the chosen verdict,
the evidence cited and the reasoning. No server, nothing clickable, nothing that
can be changed by accident. It is the answer to "how does a human review this".

Move 4 ends on `python -m harness.report`, which puts every run on one page — the
scenario, each source's verdict with the evidence it cited, and the steps
underneath. It reads the manifest only with `--reveal` and says on the page which
of the two it did. It computes no score; that is T20.

Move 2 before move 3, because a human verdict written after seeing the model's
measures nothing. Move 4 before the reveal, because the comparison has to be
made on the evidence alone. A demo that does these in another order is
demonstrating something the study does not claim.

Three things are worth saying out loud in any demo, because they look like
gaps and are choices:

- **The runner decides nothing.** No pass, no fail. If it decided, the answer
  would already be in the evidence both judges read.
- **A missing verdict is excluded and counted, never read as satisfied**
  (D-015). If a judge call fails during the demo, show it rather than hiding
  it — it makes the point better than a clean run.
- **The tool refuses to compute agreement on a handful of runs.** It prints
  the comparison and then says the sample is too small.

## Pre-flight

Run through this the day before, not on the day.

- [ ] On `feature/week01-v1`, working tree clean, `app/data/db.json` not modified
- [ ] `npm --prefix app run reset` works and the server starts
- [ ] `GEMINI_API_KEY` is set — check with one real judge call, not by looking at `.env`
- [ ] P-003 still returns all three verdicts, if anything has changed about what
      goes into its `{TRACE}` slot (D-018 is the last time that happened)
- [ ] `data/` holds no leftover verdict files from a previous demo
- [ ] The evidence bundles you intend to use exist, and you have their run ids
- [ ] A recorded result is in the deck as a fallback

## When it goes wrong

Stop and move to the recorded result. Do not debug in front of the room — the
failure modes seen so far are a free-tier 503 wave, a UTF-16 `.env`, and a
branch left on `defect/v2` where `harness/judge.py` does not exist. None of
them is quick to fix with people watching, and all of them look worse than
they are.

## Keeping a demo honest

Never claim blinding the demo does not have. With two runs produced minutes
apart by the person judging them, **blindness to version does not hold** —
what holds is that the human verdict was written before the model was called.
Say which is which. In the real T25/T26 run the bundles accumulate across all
four builds and the form serves them in a shuffled order, and that is where
version-blinding becomes real.
