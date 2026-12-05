# Final submission checklist

Verified in the build environment (2026-12-05):
- [x] Repo layout: README.md, SUBMISSION.md, Dockerfile, requirements.txt (all pinned), src/, tests/ (plus data/, benchmarks/, docs/)
- [x] 63 tests pass, also inside a fresh venv built only from `requirements.txt` (`pip freeze` == file)
- [x] Sample run (50,000 trades) finishes in about 3-4 s; two runs give byte-identical output
- [x] Benchmarks regenerated from the final code (`BENCHMARKS.md`, `benchmarks/results/benchmark_results.json`)
- [x] SUBMISSION.md is under 800 words (778 by `wc -w`)

NOT verified here (no Docker daemon in the build environment):
- [ ] `make run` / `docker build` on your machine. Run it once before submitting.

Yours to do (placeholders in SUBMISSION.md):
- [ ] Candidate name, college and roll number
- [ ] GitHub repository URL
- [ ] Target commit SHA (after the final commit)
- [ ] Read `docs/AI_FLAW_NOTES.md` and keep only audit-log entries you can explain and that match what happened
- [ ] Send name/roll, problem ("Problem 1 - High-Precision Bond Pricing Engine"), repo URL and SHA to the coordinator before Sunday 5:00 PM IST
- [ ] No pushes to the submitted branch after the cutoff
