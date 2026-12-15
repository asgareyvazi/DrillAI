# Mission 37 — product boundaries and implementation audit

**Status: partial / not accepted.** This is a bounded source inspection, not a completed audit of every line, mission or security property. The [capability ledger](MISSION37-CAPABILITY-LEDGER.json) classifies major groups once each; the [historical catalogue](MISSION37-HISTORICAL-CATALOGUE.md) is a filename-based entry point, not a certification of Missions 1–36.

## Charter and ownership

DrillAI owns drilling intelligence: authorized document ingestion, retrieval, explanation, evidence and bounded tool use. Drill Master owns DDR/report import, OCR as a reporting workflow, authoring and NPT management. Prog-Proc owns authoritative Program/Procedure authoring, revisions, approval and exports. Generic document OCR may remain an AI ingestion component; owning an AI copy does not make DrillAI the authoritative report manager. None of these boundaries proves an external integration exists.

Current [navigation](../../frontend/src/components/layout/AppShell.tsx), [routes](../../frontend/src/App.tsx), domain models and migrations continue to expose legacy products. They are not removed in this increment: existing versions, approvals, linked source identity and users depend on them. Before isolation, inventory live consumers and persisted rows, agree authoritative IDs, tenant mapping, document/version semantics, retention and export, run a reversible migration with reconciliation, then gate legacy write paths with an explicit rollback plan. No cross-repository changes are authorized. Rebinding and stale indicators from M36 remain local provenance mechanisms, not evidence of a Prog-Proc integration. Equipment profiles remain descriptive only; their authoritative owner is unconfirmed, and no profile physically qualifies an engineering calculation.

## Target architecture and current evidence

1. **Identity and authorization:** [API dependencies](../../backend/src/drillai/api/deps.py), [action catalog](../../backend/src/drillai/security/catalog.py), and [document access](../../backend/src/drillai/documents/access.py) provide org, role and source/quarantine checks. Enforce permissions at the endpoint and again for tools; review per-document entitlements and external tenant mapping before deployment.
2. **Ingestion and index:** [pipeline](../../backend/src/drillai/ingestion/pipeline.py) and [retriever](../../backend/src/drillai/rag/retriever.py) are existing shared infrastructure. Retrieval filters org and well/project, checks parent/child consistency and quarantine, ranks a bounded recency shortlist, and reports truncation. It does not itself prove the relevance, currency or correctness of every result. New evidence search uses lexical-only retrieval and rejects tokenless requests because metadata fallback must not be presented as evidence.
3. **Model and context:** use the existing [provider registry](../../backend/src/drillai/ai/providers.py), [router](../../backend/src/drillai/ai/router.py) and privacy ceiling, not a parallel model stack. An explicit configured provider, real model and operator-approved data policy are prerequisites for demonstrating generated answers. Stub output and synthetic retrieval are not real model or offline-model evidence.
4. **Grounded answers:** source/version identities, quoted spans, page/region, authorization and conflict/uncertainty must travel with each claim; invalid and unsupported claims must be refused before display. Markers or exact string matching alone do not demonstrate entailment. Conversation history must be bounded, authorized and re-grounded against the current source set; prior citation numbers are not reusable. The current catalogue [advisor](../../backend/src/drillai/drilling/advisor.py) is not unrestricted conversational QA.
5. **Controlled agents:** the [registry and tools](../../backend/src/drillai/ai/agents.py) and [guardrails](../../backend/src/drillai/ai/guardrails.py) are building blocks, not proof of agent autonomy. Every tool requires independent authorization, scoped input, auditable decisions and explicit effect level. No AI approval, field qualification or rig action is implied.
6. **Integrations:** require documented, versioned Drill Master / Prog-Proc contracts, service identity, least-privilege scope, source and revision IDs, freshness/deletion semantics, retries, audit, consent and rollback; none has been verified. Generic telemetry connectors do not establish these adapters.
7. **Evaluation:** record separate retrieval recall, source correctness/precision, unsupported-claim/refusal behavior, prompt-injection and permission leakage, follow-up and provider availability. Use independent reviewed corpora alongside identified synthetic tests; do not present lexical matches or synthetic examples as a reviewed benchmark.

## Assistant PRs #3–#10: implementation review

All are open and unmerged. #3 is independent; #4–#10 are a stacked line from an earlier common base. They do not establish a merged feature or passing release.

| PR | Examined implementation and disposition |
|---|---|
| [#3](https://github.com/asgareyvazi/DrillAI/pull/3) | `assistant/corpus.py` reuses ingestion/retrieval with a synthetic corpus org/project scope, and `assistant/ask.py` adds extractive claims, numeric checks and source offsets. Useful patterns; the local synthetic org is not a production authentication/tenant mapping. Requires reconciliation with existing scope/ACL and review of claim entailment. |
| [#4](https://github.com/asgareyvazi/DrillAI/pull/4) | Adds Python 3.11 baseline CI; some dedicated jobs passed while existing end-to-end/Windows jobs failed. Do not replace the strict existing gates with a smaller one. |
| [#5](https://github.com/asgareyvazi/DrillAI/pull/5) | `assistant_app.py`, `assistant/storage.py`, `assistant/service.py` and UI form a second standalone app and SQLite document/conversation store. Its shown router/store lack the main app's principal/organization enforcement; unsuitable for multi-tenant adoption without redesign. Several checks cancelled. |
| [#6](https://github.com/asgareyvazi/DrillAI/pull/6) | NDJSON status then validated final answer, static launcher guard and Windows work. Useful withholding of unvalidated tokens; not proof of claim entailment or a successful Windows release. |
| [#7](https://github.com/asgareyvazi/DrillAI/pull/7) | Refusal answers drop citations; good invariant to port with the future unified answer contract. |
| [#8](https://github.com/asgareyvazi/DrillAI/pull/8) | Bounded stored history, excluding old citation metadata; needs per-user/tenant scope and current-source revalidation before reuse. |
| [#9](https://github.com/asgareyvazi/DrillAI/pull/9) | Evaluation harness and synthetic corpus/QA; useful regression framework, not independently reviewed or real-provider validation. Dedicated checks show failures/cancellations. |
| [#10](https://github.com/asgareyvazi/DrillAI/pull/10) | Filters returned citations to marker indices used in text; range-valid marker is not evidence the cited passage supports the claim. Dedicated assistant and existing end-to-end checks failed. |

No PR was merged or cherry-picked; there are two competing designs and neither is safely deployable as a multi-tenant production assistant without further review.

## Open gates and roadmap

- P0: preserve current failures and fix CP135. The [CI gate](../../.github/workflows/ci.yml) runs the deployed image and verifies the [synthetic DDR corpus](../../backend/src/drillai/ingestion/data/synthetic_ddr_ocr_quality_v3.json); it is shared OCR evidence, not removable because DDR ownership changed. At M36 exact SHA `fa4661a`, CER 0.1084, WER 0.1551 but critical exact 0.8021 (Persian 0.6146, table 0.5208, two-column 0.8542), below the 0.90 overall and stratum threshold. No threshold/corpus/CI changes here.
- P0: investigate intermittent Windows `net::ERR_NO_BUFFER_SPACE` history fetch; same M36 SHA passed one Windows run and failed another. Root cause is unknown. Preserve the original gate.
- P1: source-specific, per-user access and current source/version identity; explicit refusal and claim-to-quote validation; compare both PR designs against existing services.
- P1: configure and test a real model; implement safe bounded conversation and source inspection; demonstrate actual UI → document ingestion/index → real model → cited answer → follow-up → recorded evaluation. None is complete here.
- P2: contract tests against authorized external product environments; transition legacy write surfaces only after owner agreement, reconciled migration and tested rollback.
