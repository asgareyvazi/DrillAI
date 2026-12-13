"""Drilling intelligence API: cockpit, timeline, NPT, DDR processing, advisor, reports, optimisation.

These endpoints are what the product's workspaces read. They add no new data of their own: each one
composes the domain services in :mod:`drillai.drilling` over the same tables the rest of the
platform uses, so the UI and the workflow runtime see identical numbers.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.ai.providers import registry_for_session
from drillai.ai.router import LlmRouter
from drillai.api.deps import AuthContext, OptionalFilter, get_db, require
from drillai.core.audit import record_audit
from drillai.core.clock import ensure_utc
from drillai.core.errors import NotFound, ValidationFailed
from drillai.db.models import Well
from drillai.drilling.advisor import ADVISOR_QUESTIONS, OperationsAdvisor
from drillai.drilling.ddr import DdrProcessor
from drillai.drilling.dependencies import DependencyGraphService
from drillai.drilling.npt import NptService
from drillai.drilling.optimisation import COMPUTED_OBJECTIVES, NOT_EVALUATED, DrillingOptimisationService
from drillai.drilling.reporting import REPORT_KINDS, ReportingService
from drillai.drilling.state import KPI_CHANNELS, KPI_SNAPSHOT_CONTRACT, WellStateService
from drillai.drilling.structured_report_exports import (
    REPORT_EXPORT_MEDIA_TYPES,
    StructuredReportExportError,
    render_structured_report_export,
)
from drillai.drilling.timeline import (
    TIMELINE_KINDS,
    TimelineService,
    encode_cursor,
    parse_cursor,
)
from drillai.rag.retriever import RetrievalQuery, RetrieveMode, _tokens, retrieve
from drillai.security.actions import authorize

router = APIRouter(tags=["drilling"])


# --------------------------------------------------------------------------- schemas


class ProcessDdrRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str | None = None
    dry_run: bool = Field(
        default=False,
        description="compute exactly what would be promoted, writing nothing",
    )


class OptimiseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parameters: list[dict[str, Any]] = Field(min_length=1, description="sweep decision variables")
    hydraulics_inputs: dict[str, Any] = Field(
        description="base inputs for hydraulics.laminar; candidate variables override matching keys"
    )
    torque_drag_inputs: dict[str, Any] | None = None
    limits: dict[str, float] = Field(
        default_factory=dict,
        description="declared rig limits, e.g. {'spp_si': 25e6, 'torque_si': 40000}",
    )
    objectives: list[dict[str, Any]] = Field(
        default_factory=list,
        description=f"objective keys restricted to what engines compute: {sorted(COMPUTED_OBJECTIVES)}",
    )
    section_id: str | None = None
    samples: int = Field(default=24, ge=2, le=500)
    title: str | None = None
    persist_recommendation: bool = True


class AdvisorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(default="where_are_we", description="one of the catalogue questions")
    use_llm: bool = Field(
        default=False,
        description=(
            "ask the configured LLM to narrate the computed sections; the LLM cannot alter facts "
            "or calculations and receives no numeric task"
        ),
    )


class EvidenceSearchRequest(BaseModel):
    """A bounded, read-only search; this is not a generated answer."""

    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=5, ge=1, le=10)


@router.post("/wells/{well_id}/evidence-search", summary="Search indexed well documents")
async def search_well_evidence(
    well_id: str,
    payload: EvidenceSearchRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
) -> dict[str, Any]:
    """Return scoped lexical excerpts, never an inferred answer or a model call.

    Reject queries without searchable terms: the generic retriever deliberately falls back to
    newest-first metadata in that case, which must not masquerade as relevant evidence here.
    """
    authorize(auth.principal, "rag.search", context={"well_id": well_id})
    if not _tokens(payload.query):
        raise ValidationFailed("query must contain searchable terms")
    well = (await session.execute(
        select(Well.id).where(Well.id == well_id, Well.org_id == auth.org_id)
    )).scalar_one_or_none()
    if well is None:
        raise NotFound("well not found")
    result = await retrieve(
        session, auth.org_id,
        RetrievalQuery(text=payload.query, mode=RetrieveMode.LEXICAL, well_id=well_id, limit=payload.limit),
    )
    return {
        "hits": [hit.model_dump() for hit in result.hits],
        "mode_used": result.mode_used,
        "notes": result.notes,
        "limitations": [
            "Lexical matches are source excerpts, not answers or verified claims.",
            "Inspect the source and its version; search does not establish correctness or approval.",
        ],
    }


# --------------------------------------------------------------------------- cockpit


@router.get("/wells/{well_id}/state", summary="Drilling state of a well")
async def well_state(
    well_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
) -> dict[str, Any]:
    """Everything the Well Cockpit shows: progress, operation, measured values, NPT, risks, gaps."""
    authorize(auth.principal, "context.read", context={"well_id": well_id})
    state = await WellStateService(session, auth.org_id).state(well_id)
    return {"state": state}


@router.get("/wells/{well_id}/timeline", summary="Merged well timeline")
async def well_timeline(
    well_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
    kinds: Annotated[list[str] | None, Query(description="filter to specific entry kinds")] = None,
    since: dt.datetime | None = None,
    until: dt.datetime | None = None,
    limit: int = Query(default=500, ge=1, le=2000),
    cursor: Annotated[
        str | None,
        Query(description="keyset position: pass back next_cursor from the previous page"),
    ] = None,
) -> dict[str, Any]:
    """One page of the merged timeline, ordered by time, then kind, then id.

    Paging is by cursor rather than by offset: the ordering key travels with the request, so a page
    cannot skip or repeat an entry when rows are written between two requests. ``next_cursor`` is
    returned whenever a full page came back — it says "ask again", not "there is certainly more",
    and a short page means the end.
    """
    unknown = [kind for kind in (kinds or []) if kind not in TIMELINE_KINDS]
    if unknown:
        from drillai.core.errors import ValidationFailed

        raise ValidationFailed(
            "unknown timeline kinds", details={"unknown": unknown, "known": list(TIMELINE_KINDS)}
        )
    after = parse_cursor(cursor) if cursor else None
    entries = await TimelineService(session, auth.org_id).build(
        well_id, since=since, until=until, kinds=kinds, limit=limit, after=after
    )
    return {
        "entries": [entry.to_dict() for entry in entries],
        "count": len(entries),
        "kinds_available": list(TIMELINE_KINDS),
        "next_cursor": encode_cursor(entries[-1]) if len(entries) == limit else None,
    }


@router.get("/wells/{well_id}/npt", summary="NPT intelligence for a well")
async def well_npt(
    well_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
    basis: str = Query(default="events", pattern="^(events|operations)$"),
    include_offsets: bool = True,
    section_id: Annotated[str | None, Query(description="scope the accounting to one hole section")] = None,
    operation_id: Annotated[str | None, Query(description="scope the accounting to one operation")] = None,
    since: dt.datetime | None = None,
    until: dt.datetime | None = None,
    case_limit: int = Query(default=500, ge=1, le=2000, description="maximum evidence rows returned"),
) -> dict[str, Any]:
    """NPT for a well, scoped if asked.

    Totals and breakdowns are computed over the whole scope by the database; the ``cases`` list is the
    evidence behind them and is bounded, with ``cases_truncated`` saying when it was cut.
    """
    summary = await NptService(session, auth.org_id).summarise(
        well_id,
        basis=basis,
        include_offsets=include_offsets,
        section_id=section_id,
        operation_id=operation_id,
        since=since,
        until=until,
        case_limit=case_limit,
    )
    return {"npt": summary.to_dict()}


@router.get("/wells/{well_id}/kpis", summary="KPI catalogue for a well")
async def well_kpis(
    well_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
) -> dict[str, Any]:
    """Permissioned one-well snapshot with metric definitions, missing policy and row lineage."""
    authorize(auth.principal, "context.read", context={"well_id": well_id})
    service = WellStateService(session, auth.org_id)
    await service._well(well_id)
    snapshot = await service.telemetry_snapshot(well_id)
    present = {item.key: item for item in snapshot.measured}
    generated_at = dt.datetime.now(tz=dt.UTC)
    observed_instants = [
        item.observed_at
        for item in present.values()
        if item.observed_at is not None and item.observed_at_basis == "source_timestamp"
    ]
    return {
        "well_id": well_id,
        "generated_at": generated_at.isoformat(),
        "as_of": max(observed_instants).isoformat() if observed_instants else None,
        "contract": dict(KPI_SNAPSHOT_CONTRACT),
        "kpis": [
            {
                "key": key,
                "label": label,
                "definition": f"Newest recorded {label.lower()} value available for this well.",
                "aggregation": KPI_SNAPSHOT_CONTRACT["aggregation"],
                "numerator": None,
                "denominator": None,
                "present": key in present,
                "value": present[key].value if key in present else None,
                "unit": present[key].unit if key in present else None,
                "source": present[key].source if key in present else None,
                "source_id": present[key].source_id if key in present else None,
                "observed_at": present[key].observed_at.isoformat() if key in present and present[key].observed_at else None,
                "observed_at_basis": present[key].observed_at_basis if key in present else "unknown",
                "received_at": present[key].received_at.isoformat() if key in present and present[key].received_at else None,
                "age_seconds": present[key].age_seconds if key in present else None,
                "freshness": present[key].freshness if key in present else "missing",
                "quality": present[key].quality if key in present else None,
                "evidence_ref": present[key].evidence_ref if key in present else None,
                "note": present[key].note if key in present else None,
                "missing_reason": (
                    None
                    if key in present
                    else "channel exists without a recorded point"
                    if key in snapshot.silent_channels
                    else "no eligible telemetry or extracted parameter value is recorded"
                ),
            }
            for key, label in sorted(KPI_CHANNELS.items())
        ],
        "present_count": len(present),
        "missing_count": len(KPI_CHANNELS) - len(present),
        "total": len(KPI_CHANNELS),
    }


# --------------------------------------------------------------------------- DDR processing


@router.post("/documents/{document_id}/process", summary="Promote a DDR into structured drilling data")
async def process_document(
    document_id: str,
    payload: ProcessDdrRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("document.ingest"))],
) -> dict[str, Any]:
    """Run the DDR → operations/events/survey/twin pipeline for one document."""
    authorize(
        auth.principal,
        "document.ingest",
        approval_id=None,
        context={"document_id": document_id},
    )
    processor = DdrProcessor(session, auth.org_id, principal=auth.principal)
    report = await processor.process(payload.document_id or document_id, dry_run=payload.dry_run)
    return {"processing": report.to_dict()}


# --------------------------------------------------------------------------- advisor


@router.get("/advisor/questions", summary="Questions the Operations Advisor can answer")
async def advisor_questions(
    auth: Annotated[AuthContext, Depends(require("well.read"))],
) -> dict[str, Any]:
    return {
        "questions": [{"key": key, "description": text} for key, text in ADVISOR_QUESTIONS.items()],
        "contract": {
            "facts": "read from recorded rows, each with its table/field source",
            "calculations": "engine outputs with engine key and version",
            "evidence": "documents, pages, excerpts, extraction method and confidence",
            "inference": "reasoning beyond the records, with the basis it rests on",
            "recommendation": "proposed actions with assumptions, constraints and approval state",
            "unknown": "what the platform does not know and how it could be obtained",
        },
    }


@router.post("/wells/{well_id}/advisor", summary="Ask the Operations Advisor about a well")
async def ask_advisor(
    well_id: str,
    payload: AdvisorRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
) -> dict[str, Any]:
    authorize(auth.principal, "context.read", context={"well_id": well_id})
    router_instance: LlmRouter | None = None
    if payload.use_llm:
        authorize(auth.principal, "rag.search", context={"well_id": well_id})
        router_instance = LlmRouter(registry=registry_for_session(session))
    # The question is validated against the catalogue here, at the boundary, so a client typo is a
    # 422 naming the valid questions instead of an unhandled domain error surfacing as a 500.
    if payload.question not in ADVISOR_QUESTIONS:
        from drillai.core.errors import ValidationFailed

        raise ValidationFailed(
            "unknown advisor question",
            details={
                "unknown": [payload.question],
                "known": sorted(ADVISOR_QUESTIONS),
                "hint": "GET /api/v1/advisor/questions returns the catalogue with descriptions",
            },
        )
    advisor = OperationsAdvisor(session, auth.org_id, llm_router=router_instance, actor=auth.principal.id)
    answer = await advisor.ask(well_id, payload.question)
    return {"answer": answer.to_dict()}


# --------------------------------------------------------------------------- reports


@router.get("/reports/kinds", summary="Report kinds the platform can assemble")
async def report_kinds(
    auth: Annotated[AuthContext, Depends(require("well.read"))],
) -> dict[str, Any]:
    return {
        "kinds": [{"key": key, "description": text} for key, text in REPORT_KINDS.items()],
        "note": (
            "a report is a structured payload separating facts, calculations, evidence, "
            "recommendations and assumptions; exports are available as JSON, PDF and XLSX"
        ),
    }


@router.get("/wells/{well_id}/reports/{kind}", summary="Build a report payload")
async def build_report(
    well_id: str,
    kind: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
    period_from: dt.datetime | None = None,
    period_to: dt.datetime | None = None,
) -> dict[str, Any]:
    report = await ReportingService(session, auth.org_id).build(
        kind, well_id, period_from=period_from, period_to=period_to
    )
    return {"report": report.to_dict()}


@router.get("/wells/{well_id}/reports/{kind}/export", summary="Export a scoped report as JSON, PDF or XLSX")
async def export_report(
    well_id: str,
    kind: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("well.read"))],
    period_from: dt.datetime | None = None,
    period_to: dt.datetime | None = None,
    export_format: Literal["json", "pdf", "xlsx"] = Query(default="json", alias="format"),
    locale: Literal["en", "fa"] = Query(default="en"),
) -> Response:
    """Build, render, audit and return an authorized tenant-scoped report attachment."""
    authorize(auth.principal, "report.export", context={"well_id": well_id, "kind": kind})
    try:
        period_from = ensure_utc(period_from) if period_from is not None else None
        period_to = ensure_utc(period_to) if period_to is not None else None
    except (ValueError, OverflowError) as exc:
        raise ValidationFailed(
            "report period bounds must include a timezone offset and be representable in UTC",
            details={"reason": str(exc)},
        ) from exc
    if period_from is not None and period_to is not None and period_to < period_from:
        raise ValidationFailed("period_to must not precede period_from")

    org_id = auth.org_id or ""
    report = await ReportingService(session, org_id).build(
        kind, well_id, period_from=period_from, period_to=period_to
    )
    try:
        serialized = render_structured_report_export(
            report.to_dict(),
            export_format=export_format,
            locale=locale,
        )
    except StructuredReportExportError as exc:
        raise ValidationFailed(
            str(exc), details={"format": export_format}
        ) from exc

    digest = hashlib.sha256(serialized).hexdigest()
    await record_audit(
        session,
        org_id=org_id,
        principal=auth.principal,
        action="report.export",
        resource_kind="well_report",
        resource_id=well_id,
        permission="report.export",
        request_id=getattr(request.state, "request_id", None),
        well_id=well_id,
        details={
            "kind": kind,
            "format": export_format,
            "locale": locale,
            "bytes": len(serialized),
            "sha256": digest,
            "period_from": period_from.isoformat() if period_from else None,
            "period_to": period_to.isoformat() if period_to else None,
        },
    )
    return Response(
        content=serialized,
        media_type=REPORT_EXPORT_MEDIA_TYPES[export_format],
        headers={
            "Content-Disposition": f'attachment; filename="drillai-{kind}.{export_format}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "ETag": f'"{digest}"',
        },
    )


# --------------------------------------------------------------------------- dependencies


@router.get("/engineering/dependencies", summary="Engineering dependency graph")
async def dependency_graph(
    auth: Annotated[AuthContext, Depends(require("engine.run"))],
) -> dict[str, Any]:
    """Port-level graph derived from engine declarations — no hard-coded wiring."""
    return {"graph": DependencyGraphService(session=None, org_id=auth.org_id).graph()}  # type: ignore[arg-type]


@router.get("/wells/{well_id}/engineering/impact", summary="What goes stale when an input changes")
async def engineering_impact(
    well_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("engine.run"))],
    ports: Annotated[list[str], Query(description="context ports that changed")],
) -> dict[str, Any]:
    service = DependencyGraphService(session, auth.org_id)
    return {"impact": await service.impact(well_id, ports)}


# --------------------------------------------------------------------------- optimisation


@router.get("/engineering/optimisation/objectives", summary="Objectives the platform can compute")
async def optimisation_objectives(
    auth: Annotated[AuthContext, Depends(require("engine.run"))],
) -> dict[str, Any]:
    return {
        "computable": [
            {"key": key, **value} for key, value in sorted(COMPUTED_OBJECTIVES.items())
        ],
        "not_evaluated": NOT_EVALUATED,
        "note": (
            "only objectives an engine actually computes may be optimised; ROP and MSE are absent "
            "because no model exists and guessing them is forbidden"
        ),
    }


@router.post("/wells/{well_id}/engineering/optimise", summary="Run a drilling parameter optimisation")
async def run_optimisation(
    well_id: str,
    payload: OptimiseRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("engine.run"))],
) -> dict[str, Any]:
    authorize(
        auth.principal,
        "optimization.run",
        approval_id=None,
        context={"well_id": well_id, "objectives": payload.objectives},
    )
    service = DrillingOptimisationService(session, auth.org_id, actor_id=auth.principal.id)
    result = await service.optimise(
        well_id=well_id,
        parameters=payload.parameters,
        hydraulics_inputs=payload.hydraulics_inputs,
        torque_drag_inputs=payload.torque_drag_inputs,
        limits=payload.limits,
        objectives=payload.objectives,
        section_id=payload.section_id,
        samples=payload.samples,
        title=payload.title,
        persist_recommendation=payload.persist_recommendation,
    )
    return {"optimisation": result}


@router.get(
    "/engineering/optimisation/{optimization_run_id}",
    summary="Why this candidate, and why not the others",
)
async def optimisation_explanation(
    optimization_run_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("engine.run"))],
) -> dict[str, Any]:
    service = DrillingOptimisationService(session, auth.org_id)
    return {"explanation": await service.explain(optimization_run_id)}


__all__ = ["OptionalFilter", "advisor_questions", "router", "well_state"]
