# Mission 34 — workspace and release evidence

**PARTIAL / NOT_ACCEPTED.** This document records observations before its own commit. Exact final-SHA CI and an independent post-push inventory must be published after the commit exists. A self-referential final SHA cannot be embedded in the same commit without changing that SHA; an issue observation is the authoritative later record, not an invented future result.

## Baseline and preservation

At startup the Arena overlay presented local HEAD `bfea530602a23bcc08efca85a136240f61c44a0d` with numerous apparent differences. Independently fetched authorized branch tip was `40f6a6f43e75a898c966538e1c6ec073927254aa`; protected main was `bfa066b28e0071880cb9191a4f1d47fdaa143e04`. All 1,300 branch-tracked files matched the actual working tree by Git blob and executable mode; 24 extra inherited browser artifacts and 28 protected records matched. The [initial full inventory](mission34-evidence/start-inventory.json) records SHA-256, size, mode, staged/tracked/untracked/ignored classifications, worktrees, nested repositories, process and port observations; [summary](mission34-evidence/start-summary.txt).

After proving the working files identical to the fetched branch, the index was aligned and the branch fast-forwarded. All 1,324 original paths were rehashed and unchanged; 24 inherited untracked artifacts were retained, no ignored files remained after alignment, and no file was deleted. Builds, dependencies, browser output and databases were directed to `/tmp/drillai-m34` and its Git-archive clone. No destructive reset, clean, force-push or main modification was used. Mission 33 final CI/workspace observation: https://github.com/asgareyvazi/DrillAI/issues/1#issuecomment-7455483523.

## Precommit verification

- Focused backend API/engine: 20 passed and 1 PostgreSQL skipped ([log](mission34-evidence/focused-api-tests.txt)); including after assembly-staleness hardening. These are synthetic software checks, not field evidence.
- Frontend: 437 tests passed in the initial complete run; its subsequent typecheck failed on new pilot tuple types. Corrected pilot passed subsequent typecheck, lint and build, and five focused component tests passed ([log](mission34-evidence/frontend-focused.txt)). Build warned about bundle size.
- Isolated real-browser BHA/topology pilot passed once ([log](mission34-evidence/browser-pilot.txt)); physical geometry was seeded by API and not all A–E journeys were performed. Isolated CP150 and the prior bounded circulation pilot passed ([CP150](mission34-evidence/cp150.txt), [circulation](mission34-evidence/circulation-browser-pilot.txt)).
- Full default backend suite was started before final hardening and no final result is claimed here. PostgreSQL-wide migration/concurrency, complete A–E, Windows and deployed CP135 were not verified locally. Docker and Tesseract executables were absent. The last independently observed deployed CP135 (Mission 33 SHA) failed; corpus and thresholds remain unchanged.

After push, independently fetch exact local/remote branch and protected main, record `git ls-remote`, all workspace paths and hashes, protected/inherited comparisons, worktrees and mission processes; publish the exact CI run/attempt and individual job results to the existing issue. No passing release or final-SHA CI is inferred in this precommit record.
