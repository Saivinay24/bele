# Fix progress (resume here)

Plan: `FIX_PLAN_2026-12-09.md`. Report: `FIX_REPORT_2026-12-09.md`. A new session reads this, runs `uv run --extra forecast pytest -q` (expect 111 passed), and continues at the first open item.

| Phase | State | Note |
|---|---|---|
| P0 plan | done | commit 8fd843d |
| P1 solution | done | commits c08e361 (agent, API, tests, evals), 62d39b2 (web UI, replay variants) |
| P2 evidence | done, one item open | harness, HTTP, scenarios, replay, latency rerun and indexed. Voice eval rerun hit the speech quota and was stopped: no new result |
| P3 documents | done | README, CLAIMS, GAPS, HONEST_LOG 23 to 30, evidence/README, SOLUTION_EXPLAINED, JURY_QA, BUSINESS, SCENARIOS (generated), PARAMETERS (9 Dec table), HUMAN_TODO, research addendum (ReMS) |
| P4 deck | done | Canva DAHdJs1EOoQ edited and saved, PDF re-exported to `../../docs/`. Slide 8 footer unchanged |
| P5 films | **built and checked, NOT rendered** | disk full. `video/render_after_review.sh` does the rest. New captures, `gen.py`, audio, CLAIMS/BRIEF/SPEC/REVIEW are in place |
| P6 form | done | `../../docs/PROTOTYPE_FORM.md`, `MENTOR_AND_SUBMIT.md` |

## Open, in order

1. Free about 3 GB of disk. Then `bash video/render_after_review.sh`. Watch both films with sound.
2. In `bele-app`: `git status`. Commit anything uncommitted (the disk filled near the end of the session).
3. Snapshot the rendered demo at the QA times in `video/bele-demo/SPEC.md` and check row 1's audio timing.
4. Rerun `eval/voice_eval.py` when the speech quota resets (`set -a; . ./.env; set +a` first).
5. Write `docs/NUMBERS_SWEEP.md` and rerun the fresh-clone test (hack-submit steps 2 and 3).
6. Update the event's `PROGRESS.md`.
7. Everything in `HUMAN_TODO.md`.

## Log
- P0: read PS 6.1, review, code, skills. Baseline 80 passed.
- P1: new states (ask_trader, dues_dispute, awaiting_funds), six gates, one-time code, operator view, Kannada-first phone. 111 passed.
- P2: 200 lots 0 violations, 557/557; 84/84; 49/53; replay 71.9 / 36.8 / 16.4.
- P5: render failed with ENOSPC, then "Low disk space". Stopped background servers and the voice eval.
