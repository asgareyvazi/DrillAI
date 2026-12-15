"""Source-aware architecture revision integrity and freshness helpers.

Audit-backed fingerprints track governed field changes, not out-of-band DB edits or field truth.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.core.clock import utc_now
from drillai.core.errors import Conflict, NotFound
from drillai.core.serialization import content_hash
from drillai.db.models import Artifact, ArtifactVersion, AuditLog, WellSection


class SectionLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    element_index: int = Field(ge=0, le=199)
    section_id: str = Field(min_length=1, max_length=64)
    kind: Literal["hole", "casing"]



def _material(section: WellSection, link: SectionLink) -> dict[str, Any]:
    if link.kind == "hole":
        values = {"from_depth_si": section.planned_top_md_si, "to_depth_si": section.planned_bottom_md_si,
                  "od_si": section.hole_diameter_si}
    else:
        values = {"from_depth_si": section.casing_top_md_si, "to_depth_si": section.casing_shoe_md_si,
                  "od_si": section.casing_od_si}
    return {"element_index": link.element_index, "section_id": section.id, "kind": link.kind, "values": values}


_SOURCE_FIELDS = {
    "hole": ("planned_top_md_si", "planned_bottom_md_si", "hole_diameter_si"),
    "casing": ("casing_top_md_si", "casing_shoe_md_si", "casing_od_si"),
}


async def _sqlite_write_lock(session: AsyncSession, model: type, org: str, row_id: str) -> None:
    """SQLite ignores FOR UPDATE. A no-op write acquires its database write lock until commit.

    Explicitly preserve updated_at; otherwise SQLAlchemy's onupdate would change master data.
    PostgreSQL uses row locks instead. This cannot govern out-of-band database rewrites.
    """
    if session.get_bind().dialect.name == "sqlite":
        await session.execute(update(model).where(model.id == row_id, model.org_id == org)
                              .values(updated_at=model.updated_at).execution_options(synchronize_session=False))


async def _source_record(session: AsyncSession, org: str, well_id: str, wellbore: str,
                         section: WellSection, link: SectionLink) -> dict[str, Any]:
    """Fingerprint the relevant audited changes as well as values, so A→B→A is not current.

    The ledger is evidence of governed section edits, not a database-enforced immutable revision
    history. Out-of-band writes or rewritten audit records cannot be certified by this fingerprint.
    """
    fields = _SOURCE_FIELDS[link.kind]
    audit = (await session.execute(select(AuditLog.id, AuditLog.before, AuditLog.after).where(
        AuditLog.org_id == org, AuditLog.resource_kind == "section", AuditLog.resource_id == section.id,
        AuditLog.action == "section.update", AuditLog.outcome == "success",
    ))).all()
    relevant = sorted(row.id for row in audit if set(fields) & (set(row.before or {}) | set(row.after or {})))
    material = _material(section, link)
    basis = {"org_id": org, "well_id": well_id, "wellbore_id": wellbore, "section_id": section.id,
             "dependency_type": link.kind, "source_kind": "planned_master_section",
             "source_fields": list(fields), "values": material["values"],
             "relevant_audit_ids": relevant}
    return {**material, "source_scope": {"org_id": org, "well_id": well_id, "wellbore_id": wellbore},
            "source_kind": "planned_master_section", "source_fields": list(fields),
            "source_revision_hash": content_hash(relevant), "source_hash": content_hash(basis),
            "captured_at": utc_now().isoformat()}


async def _get(session: AsyncSession, org: str, artifact_id: str, version_id: str | None = None, *, lock: bool = False):
    if lock:
        await _sqlite_write_lock(session, Artifact, org, artifact_id)
    stmt = select(Artifact).where(Artifact.id == artifact_id, Artifact.org_id == org, Artifact.kind == "well_architecture").execution_options(populate_existing=True)
    artifact = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if not artifact:
        raise NotFound("well architecture not found")
    stmt_v = select(ArtifactVersion).where(ArtifactVersion.org_id == org, ArtifactVersion.artifact_id == artifact.id)
    stmt_v = stmt_v.where(ArtifactVersion.id == version_id) if version_id else stmt_v.where(ArtifactVersion.version == artifact.current_version)
    version = (await session.execute(stmt_v)).scalar_one_or_none()
    if not version:
        raise NotFound("architecture revision not found")
    if version.schema_key != "well_architecture" or version.content_hash != content_hash(version.payload):
        raise Conflict("architecture revision integrity check failed")
    return artifact, version


async def _fresh(session: AsyncSession, org: str, artifact: Artifact, version: ArtifactVersion, *, lock: bool = False) -> list[dict[str, Any]]:
    changed = []
    for old in sorted(version.payload.get("section_links", []), key=lambda item: (item["section_id"], item["element_index"])):
        if lock:
            await _sqlite_write_lock(session, WellSection, org, old["section_id"])
        stmt = select(WellSection).where(
            WellSection.org_id == org, WellSection.wellbore_id == artifact.wellbore_id,
            WellSection.id == old["section_id"],
        )
        section = (await session.execute((stmt.with_for_update() if lock else stmt).execution_options(populate_existing=True))).scalar_one_or_none()
        link = SectionLink.model_validate({k: old[k] for k in ("element_index", "section_id", "kind")})
        info = {"section_id": old["section_id"], "element_index": old["element_index"], "kind": old["kind"]}
        if section is None:
            changed.append({**info, "reason": "source_missing", "fields": []})
            continue
        current = await _source_record(session, org, artifact.well_id or "", artifact.wellbore_id or "", section, link)
        differences = [{"field": key, "before": value, "after": current["values"].get(key)}
                       for key, value in old.get("values", {}).items() if current["values"].get(key) != value]
        if not old.get("source_hash"):
            changed.append({**info, "reason": "legacy_source_without_revision_fingerprint", "fields": differences})
        elif current["source_hash"] != old["source_hash"]:
            changed.append({**info, "reason": "source_fields_changed" if differences else "source_revision_changed",
                            "fields": differences})
    return changed




def program_capacity_basis(run: Any) -> dict[str, Any]:
    """Describe only computed outputs; preserve uncertainty and the exact run reference."""
    if run.engine_key == "wellbore.multi_annulus_capacity":
        totals = run.outputs["annulus_totals"]
        shown = "; ".join(f"{item['annulus_id']}: {item['volume_si']:.9g} m3" for item in totals[:8])
        suffix = f"; {len(totals) - 8} more annuli in the exact run" if len(totals) > 8 else ""
        return {"topic": "architecture_capacity_scenario",
                "statement": (f"Declared geometric annuli: {shown}{suffix}. "
                              f"Innermost flow volume {run.outputs['innermost_flow_volume_si']:.9g} m3. "
                              "Nominal concentric geometry, not cement placement or field verification."),
                "basis": "assumption",
                "reason": "Declared physical components and capacity assumptions require independent engineering review.",
                "source_references": [{"kind": "engine_run", "id": run.id}]}
    return {
        "topic": "architecture_capacity_scenario",
        "statement": (f"Declared architecture capacity: annular volume {run.outputs['annulus_volume_si']:.9g} m3; "
                      f"string internal volume {run.outputs['string_volume_si']:.9g} m3. "
                      "Nominal single-flow-path geometry; not a complete well design or field measurement."),
        "basis": "assumption",
        "reason": "Operator-declared geometry and engine assumptions require independent engineering review.",
        "source_references": [{"kind": "engine_run", "id": run.id}],
    }
