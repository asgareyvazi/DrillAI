DrillAI — Product Scope

What DrillAI is
A standalone drilling-domain AI assistant. A drilling engineer gives it documents
(reports, programs, procedures, standards, handbooks) and asks questions in natural
language. DrillAI answers with citations to those documents, and calls its own
deterministic engineering engines for every number.

What DrillAI is not
DrillAI is one of three separate products. It shares no package and no code with them.

Not DrillAI	Owner
Daily drilling report entry, NPT logging, operational data capture	DrillMaster
Generation of drilling programs and procedures	Prog-Proc
An in-app chatbot over a user's own DDR database	DrillMaster (its own built-in chatbot)

Non-negotiable principles
1. The LLM performs no engineering arithmetic. Every number comes from a deterministic
   engine inside this repository, recorded as an EngineRun with engine key and version.
2. Every answer carries source citations resolving to a document, page and excerpt.
3. Missing data, uncertainty and source conflict are stated explicitly, never smoothed over.
4. No engineering value is invented, inferred or guessed without a cited source.
5. DrillAI does not own operational data. It reads the documents the user gives it.

Version 1 scope
In scope:
• Ingest PDF, DOCX, XLSX and plain text documents into a local corpus.
• Structured-first retrieval (metadata, lexical, optional semantic, hybrid).
• Question answering using the six-part answer contract already used by the existing
  advisor (facts, calculations, evidence, inference, recommendation, unknown), adapted
  to run over the user's document corpus instead of operational database rows.
• Tool calls into existing engineering engines, read-only, with recorded provenance.
• An evaluation set with a measured citation-accuracy number.

Out of scope for version 1:
• DDR, NPT and operational data entry.
• Program and procedure generation.
• Digital Twin, workflow runtime, enterprise multi-tenancy.
• React frontend, PostgreSQL and Docker, unless a networked edition is explicitly decided.
• Training or fine-tuning a model.

Deployment decision
Target: offline-first. Today the code defaults to the stub provider (EchoProvider), an
offline deterministic provider; ollama and openai_compatible endpoints are already
supported by the provider layer. A later PR will change the default to a local
OpenAI-compatible endpoint (for example ollama) and add an egress guard proven by test.
Cloud providers remain opt-in and off by default. Rationale: document confidentiality is
not tradeable against answer quality, and citation-constrained answering reduces how much
the model size matters.

Interface decision
Decision: PySide6 desktop on Windows, consistent with DrillMaster and Prog-Proc. The
assistant layer will be callable in-process, so the product will not require a local HTTP
server. The existing React frontend and FastAPI layer are frozen, not deleted, so a
networked edition remains possible without rewriting the core.

Frozen areas
These paths stay in the tree, receive no new features, and are excluded from the product
path: api/, security/, observability/, telemetry/, twin/, workflow/, operations/,
engineering/, drilling/ (except as the reference for the answer contract), ingestion/ocr*,
frontend/, Dockerfile, nginx.conf. Planned: a later PR (PR-2) will move their tests into a
separate CI job; today the full backend suite runs in a single job.

Deletion policy
Nothing is deleted without explicit written approval from the repository owner.
Deletion candidates are listed in the audit report and must be approved one by one.

Definition of done for version 1
• 30 evaluation questions across 6 categories.
• 100% of claim sentences carry a citation that resolves to real document text.
• 0 ungrounded engineering numbers in the evaluation run.
• Zero outbound connection attempts in offline mode, proven in CI.
• Runs on Windows from a single installed application.
