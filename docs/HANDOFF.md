# Full-capability sprint handoff

Phase A is open. No phase has been certified by this sprint. The production-bundle E2E change is a hypothesis test, not an established fix for Windows ERR_NO_BUFFER_SPACE. PR #11 targets `arena/9d8f5568-drillai`.

1. Inspect Actions run 49083874742 and the latest run for the current commit: compare Linux and native Windows gates, including the survey-station test and supply-chain gate; download Compose diagnostics and OCR artifacts. Do not infer success from another SHA.
2. Correct any failures using their logs. Trigger two sequential runs of the same final SHA (`gh workflow run ci.yml --ref arena/9a9e1e3d-drillai`, then wait for completion before the next because the workflow cancels concurrent runs). Record both run IDs, exact SHA and all gate outcomes. Compare against prior dev-server failures; don't claim root cause without evidence.
3. Keep the OCR thresholds unchanged. Investigate the synthetic renderer and image preprocessing, and request real anonymized DDR samples from the owner. No field-accuracy claim is justified without them. Live vendor tests require owner policy authorization and vendor evidence.
4. Only after Phase A's exit criteria, audit the actual code, history and register for Phase B; then deliver the requested C–F vertical slices and their independent-oracle, security, accessibility and operations evidence. Do not infer UI completeness from engine coverage. Rewrite the English and Persian capability reports only after that audit.

Local on the Phase A experiment: both client variants built; typecheck and E2E inventory (130) passed. Browser tests and native Windows were not run locally. The parent SHA's run 49072503606 failed OCR and passed the Windows job; it does not certify this branch.

## Update: run 49083969379

This run finished **failure**. Linux/Windows supply-chain gates passed. Linux and Windows each failed the CP16 README contract guard, which was reproduced and repaired locally on a later working tree. Linux OCR failed (Persian CER 0.229478, WER 0.293367, critical exact 0.614583). Both production-bundle E2E gates failed; at least the two locally reproduced identity failures are because production intentionally omits the dev-only role switch. The same two pass with the dev server. Migrate journeys to seeded authenticated sessions; never enable dev impersonation in production. Do not attribute the transport issue to Vite until comparable repeated runs exist. Consult `SPRINT_LOG.md` for details and artifacts. The earlier run 49083874742 was canceled by a newer push.

## Exact-SHA repeats on 99ff7e0

Runs 49088053295 and 49090717722 both finished with Linux and Windows backend and supply-chain steps passing, Linux OCR failing and both production-bundle E2E gates failing. Windows survey-station coverage is included in the passing Windows backend suite. Both runs have Compose, OCR and browser artifacts. They repeat the failure; they do not establish a Windows transport fix. This handoff update has a different SHA.

## Current continuation — package 8

See `mission-reports/WINDOWS-PHASE1-PACKAGE8-FA.md` and `WINDOWS-ENGINEERING-OWNER-VALIDATION-FA.md`. Exact SHA `92b3b2f7f69d43a0baefb76faa8b6fcfaa9def3f` passed native Windows quickstart run 49246822453, including cooperative live-server/backup lock and process-exit regression; full CI 49246822493 was still running with Linux OCR already failed when recorded. Prior full CI 49240132252 failed OCR and main browser both OS, with 33 annotated browser locations each. Continue migrating main production-bundle E2E journeys to actual seeded sessions, not dev impersonation; preserve assertions and investigate remaining failures individually. Lock excludes non-cooperating writers. Do not interpret successful smoke tests or 258 engine tests as field or production acceptance. Obtain authorized anonymized DDR and independent engineering evidence via the owner; both safety-critical engines remain NEEDS_FIELD_VALIDATION.

## Current continuation — package 9

See `mission-reports/WINDOWS-PHASE1-PACKAGE9-FA.md`. At `4a584d8213ea3d0180269ef9293479d1f481d1ef`, native Windows quickstart 49256197678 passed the seven authenticated production accessibility journeys and all other smoke steps. Full CI 49256197700 failed Linux deployment OCR and full browser on both OSes; Linux and Windows backend and supply-chain passed, as did Windows independent frontend reliability. Locally the 11 authenticated production journeys passed. The other 116 main journeys are not all migrated: continue with real seeded sessions and CSRF, never production dev impersonation. Do not ascribe every failure to roles: run 49250339509 also annotated a survey import 422; the browser artifact download returned EOF and its cause remains unknown. The diagnostic verifier now retains up to 40 reviewed failure locations; thresholds and execution verification remain unchanged. OCR field and authorized holdout evidence remain outstanding; both safety-critical engines still need field validation.
