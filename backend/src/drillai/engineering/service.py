"""Tenant-scoped, append-only lifecycle for versioned drilling programs and procedures."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.core.errors import Conflict, NotFound, ValidationFailed
from drillai.core.serialization import content_hash
from drillai.db.base import utc_now
from drillai.db.models import (
    ApprovalRequest,
    Artifact,
    ArtifactVersion,
    Document,
    EngineRun,
    RawArtifact,
    ValidationFinding,
)
from drillai.documents.access import document_not_quarantined_condition
from drillai.documents.scope import DocumentScope, DocumentScopeResolver, validate_source_scope
from drillai.engineering.capacity_scenario import (
    capacity_input_basis_hash,
    declared_hole_intervals,
    generated_capacity_basis,
)
from drillai.engineering.products import (
    SCHEMA_KEYS,
    normalize_payload,
    product_validation_findings,
    validation_state,
)
from drillai.engineering.well_design import (
    load_design_sources,
    make_snapshot,
    missing_design_basis,
    section_design_basis,
    sections_match_payload,
    trajectory_basis,
)

_VALIDATION_RULESETS = {
    "program": "drillai.program-structure.v5",
    "procedure": "drillai.procedure-structure.v3",
}


class EngineeringProductService:
    """Application services for structured program/procedure authoring and human control gates."""

    def __init__(self, session: AsyncSession, org_id: str) -> None:
        if not org_id:
            raise NotFound("the authenticated principal has no organisation scope")
        self.session = session
        self.org_id = org_id

    async def list_for_well(
        self, well_id: str, *, kind: str | None = None
    ) -> list[tuple[Artifact, ArtifactVersion | None]]:
        scope = await DocumentScopeResolver(self.session, org_id=self.org_id).resolve(
            DocumentScope(well_id=well_id)
        )
        statement = select(Artifact).where(
            Artifact.org_id == self.org_id,
            Artifact.well_id == scope.well_id,
            Artifact.kind.in_(("program", "procedure")),
        )
        if kind is not None:
            statement = statement.where(Artifact.kind == kind)
        rows = (
            (await self.session.execute(statement.order_by(Artifact.updated_at.desc(), Artifact.id)))
            .scalars()
            .all()
        )
        result: list[tuple[Artifact, ArtifactVersion | None]] = []
        for artifact in rows:
            version = await self._version_number(artifact.id, artifact.current_version)
            result.append((artifact, version))
        return result

    async def get(self, artifact_id: str, *, for_update: bool = False) -> Artifact:
        statement = select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.org_id == self.org_id,
            Artifact.kind.in_(("program", "procedure")),
        )
        if for_update:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        artifact = (await self.session.execute(statement)).scalar_one_or_none()
        if artifact is None:
            raise NotFound(f"engineering artifact {artifact_id!r} not found")
        return artifact

    async def get_version(self, artifact: Artifact, version_id: str) -> ArtifactVersion:
        row = (
            await self.session.execute(
                select(ArtifactVersion).where(
                    ArtifactVersion.id == version_id,
                    ArtifactVersion.artifact_id == artifact.id,
                    ArtifactVersion.org_id == self.org_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFound(f"version {version_id!r} not found on artifact {artifact.id!r}")
        return row

    async def get_current_version(self, artifact: Artifact) -> ArtifactVersion:
        version = await self._version_number(artifact.id, artifact.current_version)
        if version is None:
            raise NotFound(
                f"current version {artifact.current_version} is missing for artifact {artifact.id!r}"
            )
        return version

    async def list_versions(self, artifact: Artifact, *, limit: int = 100) -> list[ArtifactVersion]:
        rows = (
            (
                await self.session.execute(
                    select(ArtifactVersion)
                    .where(
                        ArtifactVersion.artifact_id == artifact.id,
                        ArtifactVersion.org_id == self.org_id,
                    )
                    .order_by(ArtifactVersion.version.desc())
                    .limit(max(1, min(limit, 200)))
                )
            )
            .scalars()
            .all()
        )
        return list(rows)

    async def create(
        self,
        *,
        kind: str,
        title: str,
        code: str | None,
        scope: DocumentScope,
        payload_model: Any,
        linked_program_version_id: str | None,
        actor_id: str,
    ) -> tuple[Artifact, ArtifactVersion]:
        if kind not in SCHEMA_KEYS:
            raise ValidationFailed("only drilling programs and controlled procedures are authorable here")
        title_clean = title.strip()
        code_clean = code.strip() if isinstance(code, str) and code.strip() else None
        if not title_clean or len(title_clean) > 300:
            raise ValidationFailed("a non-empty title of at most 300 characters is required")
        resolved = await DocumentScopeResolver(self.session, org_id=self.org_id).resolve(scope)
        if resolved.well_id is None:
            raise ValidationFailed("engineering products require an explicit well scope")
        if code_clean:
            existing_code = (
                await self.session.execute(
                    select(Artifact.id).where(Artifact.org_id == self.org_id, Artifact.code == code_clean)
                )
            ).scalar_one_or_none()
            if existing_code is not None:
                raise Conflict(
                    "an engineering artifact with this organization-scoped code already exists",
                    details={"code": code_clean},
                )
        schema_key, schema_version = SCHEMA_KEYS[kind]
        now = utc_now()
        normalized = normalize_payload(payload_model, actor_id=actor_id, authored_at=now)
        if normalized.get("source_reconciliations"):
            raise ValidationFailed("source decisions can only be recorded against an existing revision")
        await self._validate_product_scope(kind, normalized, resolved)
        source_lineage = await self._resolve_source_lineage(normalized, resolved)
        program_link = (
            await self._resolve_program_link(
                linked_program_version_id,
                expected_scope=resolved,
            )
            if kind == "procedure" and linked_program_version_id
            else None
        )
        if kind == "program" and linked_program_version_id is not None:
            raise ValidationFailed("a drilling program cannot reference another program revision")
        digest = self._content_hash(
            schema_key=schema_key,
            schema_version=schema_version,
            payload=normalized,
            source_lineage=source_lineage,
            linked_program=program_link,
        )
        artifact = Artifact(
            org_id=self.org_id,
            project_id=resolved.project_id,
            well_id=resolved.well_id,
            wellbore_id=resolved.wellbore_id,
            section_id=resolved.section_id,
            operation_id=resolved.operation_id,
            kind=kind,
            title=title_clean,
            code=code_clean,
            status="draft",
            current_version=1,
            owner=actor_id,
            domain_pack="drilling_engineering",
            tags=[],
            is_template=False,
            is_demo_fixture=False,
        )
        self.session.add(artifact)
        await self.session.flush()
        version = ArtifactVersion(
            org_id=self.org_id,
            artifact_id=artifact.id,
            version=1,
            state="draft",
            schema_key=schema_key,
            schema_version=schema_version,
            payload=normalized,
            authored_by=actor_id,
            authored_at=now,
            change_reason="Initial draft",
            content_hash=digest,
            validation_summary={
                "source_lineage": source_lineage,
                "linked_program": program_link,
                "validation": None,
            },
            engine_run_ids=[item["id"] for item in source_lineage if item.get("kind") == "engine_run"],
        )
        self.session.add(version)
        await self.session.flush()
        return artifact, version

    async def revise(
        self,
        *,
        artifact_id: str,
        expected_current_version: int,
        payload_model: Any,
        linked_program_version_id: str | None,
        linked_program_was_supplied: bool,
        change_reason: str,
        actor_id: str,
        allow_reconciliation_append: bool = False,
    ) -> tuple[Artifact, ArtifactVersion]:
        artifact = await self.get(artifact_id, for_update=True)
        current = await self.get_current_version(artifact)
        if artifact.current_version != expected_current_version:
            raise Conflict(
                "artifact changed since this draft was read",
                details={
                    "expected_current_version": expected_current_version,
                    "actual_current_version": artifact.current_version,
                },
            )
        if current.state == "in_review":
            raise Conflict(
                "reject the submitted revision before creating another one",
                details={"version_state": current.state},
            )
        if artifact.status == "archived":
            raise Conflict("archived engineering artifacts cannot be revised")
        if not change_reason.strip():
            raise ValidationFailed("a change reason is required for every new revision")
        resolved_scope = DocumentScope(
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            wellbore_id=artifact.wellbore_id,
            section_id=artifact.section_id,
            operation_id=artifact.operation_id,
        )
        now = utc_now()
        normalized = normalize_payload(payload_model, actor_id=actor_id, authored_at=now)
        old_decisions = (current.payload or {}).get("source_reconciliations", [])
        new_decisions = normalized.get("source_reconciliations", [])
        if (not allow_reconciliation_append and new_decisions != old_decisions) or (
            allow_reconciliation_append
            and (new_decisions[:-1] != old_decisions or len(new_decisions) != len(old_decisions) + 1)
        ):
            raise ValidationFailed(
                "source decision history can only be appended by the reconciliation workflow"
            )
        if artifact.kind == "program" and not allow_reconciliation_append:
            new_sections = {
                item.get("section_id"): item
                for item in normalized.get("sections", [])
                if item.get("section_id")
            }
            for old_section in (current.payload or {}).get("sections", []):
                new_section = new_sections.get(old_section.get("section_id"))
                for field in (
                    "hole_diameter",
                    "planned_md_from",
                    "planned_md_to",
                    "mud_density_min",
                    "mud_density_max",
                ):
                    previous = old_section.get(field)
                    if (isinstance(previous, dict) and previous.get("state") == "conflicting"
                            and (not new_section or new_section.get(field) != previous)):
                        raise Conflict("persisted section conflicts require an explicit source decision")
        if (current.payload or {}).get("design_snapshot") and not normalized.get("design_snapshot"):
            raise ValidationFailed("a source-linked program revision cannot discard its design snapshot")
        if (current.payload or {}).get("architecture_snapshot") and not normalized.get(
            "architecture_snapshot"
        ):
            raise ValidationFailed(
                "a source-linked program revision cannot silently discard its architecture snapshot"
            )
        if (current.payload or {}).get("topology_snapshot") and not normalized.get("topology_snapshot"):
            raise ValidationFailed("a source-linked program revision cannot silently discard its topology snapshot")
        await self._validate_product_scope(artifact.kind, normalized, resolved_scope)
        source_lineage = await self._resolve_source_lineage(normalized, resolved_scope)
        program_link = None
        if artifact.kind == "procedure":
            prior_summary = dict(current.validation_summary or {})
            prior_link = prior_summary.get("linked_program") or {}
            if linked_program_was_supplied:
                selected_program_version_id = linked_program_version_id
            else:
                selected_program_version_id = prior_link.get("version_id")
            program_link = (
                await self._resolve_program_link(
                    selected_program_version_id,
                    expected_scope=resolved_scope,
                )
                if selected_program_version_id
                else None
            )
        elif linked_program_was_supplied and linked_program_version_id is not None:
            raise ValidationFailed("a drilling program cannot reference another program revision")
        schema_key, schema_version = SCHEMA_KEYS[artifact.kind]
        digest = self._content_hash(
            schema_key=schema_key,
            schema_version=schema_version,
            payload=normalized,
            source_lineage=source_lineage,
            linked_program=program_link,
        )
        next_number = artifact.current_version + 1
        result = await self.session.execute(
            update(Artifact)
            .where(
                Artifact.id == artifact.id,
                Artifact.org_id == self.org_id,
                Artifact.current_version == expected_current_version,
            )
            .values(current_version=next_number, status="draft", updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise Conflict(
                "another author created a revision first",
                details={"expected_current_version": expected_current_version},
            )
        artifact.current_version = next_number
        artifact.status = "draft"
        artifact.updated_at = now
        if current.state == "draft":
            current.state = "superseded"
        version = ArtifactVersion(
            org_id=self.org_id,
            artifact_id=artifact.id,
            version=next_number,
            state="draft",
            schema_key=schema_key,
            schema_version=schema_version,
            payload=normalized,
            authored_by=actor_id,
            authored_at=now,
            change_reason=change_reason.strip(),
            supersedes_version_id=current.id,
            content_hash=digest,
            validation_summary={
                "source_lineage": source_lineage,
                "linked_program": program_link,
                "validation": None,
            },
            engine_run_ids=[item["id"] for item in source_lineage if item.get("kind") == "engine_run"],
        )
        self.session.add(version)
        await self.session.flush()
        return artifact, version

    async def verify_revision_integrity(self, artifact: Artifact, version: ArtifactVersion) -> dict[str, Any]:
        """Re-resolve tenant-scoped lineage and verify the immutable payload fingerprint before export."""
        expected_schema = SCHEMA_KEYS.get(artifact.kind)
        if expected_schema != (version.schema_key, version.schema_version):
            raise Conflict("stored revision schema does not match the registered product schema")
        summary = dict(version.validation_summary or {})
        scope = DocumentScope(
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            wellbore_id=artifact.wellbore_id,
            section_id=artifact.section_id,
            operation_id=artifact.operation_id,
        )
        current_lineage = await self._resolve_source_lineage(
            version.payload or {},
            scope,
            stored_lineage=summary.get("source_lineage") or [],
        )
        if current_lineage != (summary.get("source_lineage") or []):
            raise Conflict("the revision source lineage changed; refusing to export an unverified snapshot")
        expected_hash = self._content_hash(
            schema_key=version.schema_key,
            schema_version=version.schema_version,
            payload=version.payload or {},
            source_lineage=current_lineage,
            linked_program=summary.get("linked_program"),
        )
        if not version.content_hash or expected_hash != version.content_hash:
            raise Conflict("stored revision content does not match its immutable content hash")
        linked_snapshot = summary.get("linked_program")
        linked_program_state = None
        if isinstance(linked_snapshot, dict):
            linked_program_state = await self._historical_program_state(linked_snapshot, scope)
        return {
            "source_lineage": current_lineage,
            "linked_program": linked_snapshot,
            "linked_program_state": linked_program_state,
            "content_hash": expected_hash,
        }

    async def validate(
        self, artifact: Artifact, version: ArtifactVersion, *, actor_id: str
    ) -> dict[str, Any]:
        """Validate one immutable revision against its exact source and registered-engine snapshots."""
        if artifact.current_version != version.version or version.state != "draft":
            raise Conflict(
                "only the current draft revision can be validated",
                details={"version": version.version, "state": version.state},
            )
        summary = dict(version.validation_summary or {})
        scope = DocumentScope(
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            wellbore_id=artifact.wellbore_id,
            section_id=artifact.section_id,
            operation_id=artifact.operation_id,
        )
        source_lineage = await self._resolve_source_lineage(
            version.payload or {},
            scope,
            stored_lineage=summary.get("source_lineage") or [],
        )
        stored_lineage = summary.get("source_lineage") or []
        if source_lineage != stored_lineage:
            raise Conflict("the revision source lineage changed; create a new revision and validate it again")
        linked_snapshot = summary.get("linked_program")
        linked_state: str | None = None
        if linked_snapshot:
            linked_version = await self._get_linked_program_version(linked_snapshot, scope, lock_sources=True)
            linked_state = linked_version.state if linked_version else "ineligible"
        engine_findings, engine_snapshots = await self._engine_validation_data(
            artifact, version, source_lineage, lock_sources=True
        )
        attached_engine_findings = await self.engine_findings(version)
        attached_engine_fingerprint = self._engine_row_fingerprint(attached_engine_findings)
        engine_findings.extend(
            {
                "rule_key": row.rule_key,
                "severity": row.severity,
                "message": row.message or "A linked registered-engine finding requires review.",
                "details": row.details or {},
            }
            for row in attached_engine_findings
        )
        if not version.engine_run_ids and not attached_engine_findings:
            engine_findings.append(
                {
                    "rule_key": "registered_engine_result_missing",
                    "severity": "warning",
                    "message": "No registered-engine run is attached to this revision; engineering calculations have not been measured by this validation endpoint.",
                    "details": {},
                }
            )
        findings = product_validation_findings(
            artifact.kind,
            version.payload or {},
            linked_program_state=linked_state,
            engine_findings=engine_findings,
        )
        expected_hash = self._content_hash(
            schema_key=version.schema_key,
            schema_version=version.schema_version,
            payload=version.payload or {},
            source_lineage=source_lineage,
            linked_program=linked_snapshot,
        )
        if expected_hash != version.content_hash:
            raise Conflict("stored revision content does not match its immutable content hash")
        state = validation_state(findings)
        now = utc_now()
        validation = {
            "state": state,
            "validated_at": now.isoformat(),
            "validated_by": actor_id,
            "content_hash": version.content_hash,
            "ruleset": _VALIDATION_RULESETS[artifact.kind],
            "engine_finding_count": len(engine_findings),
            "engine_run_snapshots": engine_snapshots,
            "attached_engine_findings_fingerprint": attached_engine_fingerprint,
            "linked_program_state": linked_state,
            "field_acceptance": "not_established",
            "findings": [item.to_dict() for item in findings],
        }

        previous = summary.get("validation")
        if (
            isinstance(previous, dict)
            and previous.get("ruleset") == validation["ruleset"]
            and previous.get("content_hash") == validation["content_hash"]
            and previous.get("engine_finding_count") == validation["engine_finding_count"]
            and previous.get("engine_run_snapshots") == validation["engine_run_snapshots"]
            and previous.get("attached_engine_findings_fingerprint")
            == validation["attached_engine_findings_fingerprint"]
            and previous.get("linked_program_state") == linked_state
            and previous.get("findings") == validation["findings"]
        ):
            return previous

        finding_rows: list[ValidationFinding] = []
        for item in findings:
            rule_key = f"{item.code}:{item.path}" if item.path else item.code
            finding = ValidationFinding(
                org_id=self.org_id,
                artifact_version_id=version.id,
                well_id=artifact.well_id,
                wellbore_id=artifact.wellbore_id,
                section_id=artifact.section_id,
                operation_id=artifact.operation_id,
                subject_kind="artifact_version",
                subject_id=version.id,
                rule_key=rule_key[:120],
                rule_version=1,
                status={"error": "failed", "warning": "warning", "info": "passed"}[item.severity],
                severity=item.severity,
                title=item.code.replace("_", " ").title()[:300],
                message=item.message,
                details={"code": item.code, "path": item.path, **item.details},
                computed_at=now,
            )
            finding_rows.append(finding)
            self.session.add(finding)
        version.validation_summary = {**summary, "validation": validation}
        await self.session.flush()
        validation["finding_ids"] = [row.id for row in finding_rows]
        version.validation_summary = {**summary, "validation": validation}
        await self.session.flush()
        return validation

    @staticmethod
    def _verify_engine_content(run: EngineRun) -> None:
        """Do not treat stored digest labels as proof that their referenced JSON is unchanged."""
        try:
            # Reject non-finite or non-JSON values rather than hashing a non-standard representation.
            json.dumps({"inputs": run.inputs, "outputs": run.outputs}, allow_nan=False)
            valid = (
                content_hash(run.inputs) == run.inputs_hash and content_hash(run.outputs) == run.outputs_hash
            )
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            raise Conflict(
                "the registered engine run's input or output content does not match its stored hash",
                details={"engine_run_id": run.id},
            )

    @staticmethod
    def _engine_record_fingerprint(run: EngineRun) -> str:
        """Bind the engineering basis, not just the mutable output-hash column."""
        basis = {
            "engine_key": run.engine_key,
            "engine_version": run.engine_version,
            "inputs_hash": run.inputs_hash,
            "outputs_hash": run.outputs_hash,
            "units": run.units,
            "assumptions": run.assumptions,
            "limitations": run.limitations,
            "status": run.status,
            "is_feasible": run.is_feasible,
            "constraint_violations": run.constraint_violations,
            "warnings": run.warnings,
        }
        # Keep pre-existing fingerprints valid; newly generated scenarios additionally bind their
        # author-time quantity/source basis and its interpretation.
        if run.input_source_kind == "program_capacity_scenario" and run.input_source_id:
            basis.update(input_source_kind=run.input_source_kind, input_source_id=run.input_source_id)
        return content_hash(basis)

    @staticmethod
    def _capacity_scenario_matches_revision(
        artifact: Artifact, version: ArtifactVersion, run: EngineRun
    ) -> bool:
        """A generated run is not evidence for a later revision with different section geometry."""
        try:
            expected = declared_hole_intervals(version.payload or {})
            # Older Mission 22 runs have no author-time input-basis hash; only their geometry can be compared.
            if run.input_source_id:
                if run.input_source_id != capacity_input_basis_hash(version.payload or {}):
                    return False
                basis = generated_capacity_basis(len(expected), run.outputs or {}, run.id)
                if (version.payload or {}).get("design_basis", []).count(basis) != 1:
                    return False
            inputs = run.inputs or {}
            actual = [item for item in inputs.get("elements", []) if item.get("kind") == "hole"]
            if run.engine_key != "wellbore.capacity" or len(expected) != len(actual):
                return False
            if inputs.get("current_depth_si") != expected[-1]["to_depth_si"]:
                return False
            for declared, saved in zip(expected, actual, strict=True):
                if any(declared[key] != saved.get(key) for key in ("from_depth_si", "to_depth_si", "od_si")):
                    return False
                # Mission 22 single-section runs predate named intervals; the artifact scope pins them.
                if saved.get("name") != declared["name"] and not (
                    len(expected) == 1 and not saved.get("name") and artifact.section_id == declared["name"]
                ):
                    return False
            return True
        except (ValidationFailed, KeyError, TypeError, ValueError):
            return False

    async def _well_design_snapshot_current(self, artifact: Artifact, version: ArtifactVersion) -> bool:
        snapshot = (version.payload or {}).get("design_snapshot")
        if not snapshot:
            return True
        if (
            artifact.kind != "program"
            or artifact.wellbore_id != snapshot.get("wellbore_id")
            or artifact.section_id
        ):
            return False
        try:
            sections, trajectory, run = await load_design_sources(
                self.session,
                self.org_id,
                artifact.wellbore_id,
                snapshot.get("trajectory_id"),
            )
            if make_snapshot(artifact.wellbore_id, sections, trajectory, run) != snapshot:
                return False
            if not sections_match_payload(sections, version.payload or {}):
                return False
            basis = (version.payload or {}).get("design_basis", [])
            if any(
                basis.count(section_design_basis(item)) != 1 for item in snapshot.get("section_details", [])
            ):
                return False
            return not (trajectory and run and basis.count(trajectory_basis(trajectory, run)) != 1)
        except (ValidationFailed, KeyError, TypeError, ValueError):
            return False

    async def _architecture_snapshot_current(
        self, artifact: Artifact, version: ArtifactVersion, *, lock_sources: bool = False
    ) -> bool:
        snapshot = (version.payload or {}).get("architecture_snapshot")
        if not snapshot:
            return True
        from drillai.engineering.architecture import _fresh, _get, program_capacity_basis

        try:
            architecture, revision = await _get(
                self.session, self.org_id, snapshot["artifact_id"], snapshot["version_id"], lock=lock_sources
            )
            if (
                artifact.kind != "program"
                or artifact.section_id is not None
                or architecture.well_id != artifact.well_id
                or architecture.wellbore_id != artifact.wellbore_id
                or architecture.current_version != revision.version
                or architecture.status != "draft"
                or revision.state != "draft"
                or revision.content_hash != snapshot["version_hash"]
            ):
                return False
            if await _fresh(self.session, self.org_id, architecture, revision, lock=lock_sources):
                return False
            run = (
                await self.session.execute(
                    select(EngineRun).where(
                        EngineRun.id == snapshot["engine_run_id"],
                        EngineRun.org_id == self.org_id,
                        EngineRun.well_id == artifact.well_id,
                        EngineRun.wellbore_id == artifact.wellbore_id,
                        EngineRun.input_source_kind == "well_architecture_revision",
                        EngineRun.input_source_id == revision.id,
                        EngineRun.engine_key.in_(["wellbore.capacity", "wellbore.multi_annulus_capacity"]),
                        EngineRun.status == "succeeded",
                    )
                )
            ).scalar_one_or_none()
            geometry_key = "physical_inputs" if "physical_inputs" in revision.payload else "capacity_inputs"
            engine_key = (
                "wellbore.multi_annulus_capacity"
                if geometry_key == "physical_inputs"
                else "wellbore.capacity"
            )
            if (
                not run
                or not run.is_feasible
                or run.engine_key != engine_key
                or run.inputs != revision.payload.get(geometry_key)
            ):
                return False
            self._verify_engine_content(run)
            if run.inputs_hash != snapshot["inputs_hash"] or run.outputs_hash != snapshot["outputs_hash"]:
                return False
            holes = [
                link["section_id"]
                for link in revision.payload.get("section_links", [])
                if link.get("kind") == "hole"
            ]
            elements = revision.payload[geometry_key].get(
                "components" if geometry_key == "physical_inputs" else "elements", []
            )
            if len(holes) != len(
                [element for element in elements if element.get("kind") in ("hole", "open_hole")]
            ):
                return False
            if set(holes) != set((version.payload or {}).get("design_snapshot", {}).get("section_ids", [])):
                return False
            if not await self._well_design_snapshot_current(artifact, version):
                return False
            return (version.payload or {}).get("design_basis", []).count(program_capacity_basis(run)) == 1
        except (Conflict, NotFound, ValidationFailed, KeyError, TypeError, ValueError):
            return False

    async def _topology_snapshot_current(
        self, artifact: Artifact, version: ArtifactVersion, *, lock_sources: bool = False
    ) -> bool:
        """Check exact, scoped topology and its transitive declared sources; not engineering approval."""
        from drillai.api.routers.circulation_design import _bha_changes, _source, _topology_payload
        from drillai.engineering.flow_topology import FlowTopology

        snap = (version.payload or {}).get("topology_snapshot")
        architecture = (version.payload or {}).get("architecture_snapshot")
        if not snap or not architecture or not artifact.well_id or not artifact.wellbore_id:
            return False
        try:
            top, rev = await _source(self.session, self.org_id, snap["artifact_id"], snap["revision_id"], lock=lock_sources)
            if (top.kind != "flow_topology" or top.well_id != artifact.well_id
                or top.wellbore_id != artifact.wellbore_id or top.project_id != artifact.project_id
                or top.status != "draft" or rev.state != "draft" or rev.version != top.current_version
                or rev.content_hash != snap["content_hash"]):
                return False
            spec = FlowTopology.model_validate(rev.payload["topology"])
            if (spec.architecture.artifact_id != architecture["artifact_id"]
                or spec.architecture.revision_id != architecture["version_id"]
                or rev.payload["architecture_hash"] != architecture["version_hash"]):
                return False
            if lock_sources:
                # Revalidate while holding locks on the exact architecture, BHA, components and products.
                candidate = await _topology_payload(self.session, self.org_id, artifact.well_id, artifact.wellbore_id, spec)
                return candidate == rev.payload
            return not await _bha_changes(self.session, self.org_id, top, rev)
        except (Conflict, NotFound, ValidationFailed, KeyError, TypeError, ValueError):
            return False

    async def topology_change_impact(self, artifact: Artifact, version: ArtifactVersion) -> list[str]:
        """Return bounded source identities/reasons, never asserting physical qualification."""
        from drillai.api.routers.circulation_design import _bha_changes, _source

        snap = (version.payload or {}).get("topology_snapshot")
        if not snap:
            return []
        try:
            top, rev = await _source(self.session, self.org_id, snap["artifact_id"], snap["revision_id"])
            if (top.kind != "flow_topology" or top.well_id != artifact.well_id
                or top.wellbore_id != artifact.wellbore_id or top.project_id != artifact.project_id):
                return ["topology_scope_or_kind"]
            changes = []
            if top.status != "draft" or rev.state != "draft" or rev.version != top.current_version:
                changes.append("topology_revision")
            if rev.content_hash != snap["content_hash"]:
                changes.append("topology_hash")
            arch = (version.payload or {}).get("architecture_snapshot") or {}
            spec = rev.payload.get("topology", {}).get("architecture", {})
            if (spec.get("artifact_id") != arch.get("artifact_id")
                or spec.get("revision_id") != arch.get("version_id")
                or rev.payload.get("architecture_hash") != arch.get("version_hash")):
                changes.append("program_architecture_binding")
            changes.extend(await _bha_changes(self.session, self.org_id, top, rev))
            return sorted(set(changes))
        except (Conflict, NotFound, ValidationFailed, KeyError, TypeError, ValueError):
            return ["topology_unavailable_or_corrupt"]

    async def _engine_validation_data(
        self,
        artifact: Artifact,
        version: ArtifactVersion,
        source_lineage: list[dict[str, Any]],
        *,
        lock_sources: bool = False,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Use only referenced persisted EngineRun results; never recalculate or invent outputs."""
        refs = {
            item["id"]: item
            for item in source_lineage
            if item.get("kind") == "engine_run" and isinstance(item.get("id"), str)
        }
        if sorted(refs) != sorted(version.engine_run_ids or []):
            raise Conflict("the revision engine-run references do not match its source-lineage snapshot")
        findings: list[dict[str, Any]] = []
        snapshots: list[dict[str, Any]] = []
        if (version.payload or {}).get("architecture_snapshot"):
            current_architecture = await self._architecture_snapshot_current(
                artifact, version, lock_sources=lock_sources
            )
            snapshots.append(
                {"id": "architecture_snapshot", "status": "current" if current_architecture else "stale"}
            )
            if not current_architecture:
                findings.append(
                    {
                        "rule_key": "architecture_snapshot_stale",
                        "severity": "error",
                        "message": "The linked architecture revision, section source, capacity run or generated basis changed; create a refreshed program revision before review or export.",
                        "details": {},
                    }
                )
        if (version.payload or {}).get("topology_snapshot"):
            current_topology = await self._topology_snapshot_current(artifact, version, lock_sources=lock_sources)
            snapshots.append({"id": "topology_snapshot", "status": "current" if current_topology else "stale"})
            if not current_topology:
                findings.append({"rule_key": "topology_snapshot_stale", "severity": "error",
                    "message": "The declared topology or its architecture, BHA, components or equipment sources changed; bind a fresh topology in a new program revision.", "details": {}})
        if (version.payload or {}).get("design_snapshot"):
            current = await self._well_design_snapshot_current(artifact, version)
            snapshots.append({"id": "well_design_snapshot", "status": "current" if current else "stale"})
            if not current:
                findings.append(
                    {
                        "rule_key": "well_design_snapshot_stale",
                        "severity": "error",
                        "message": "The linked well-section or planned-trajectory basis changed, or the source-derived content was edited. Refresh the design basis in a new revision before review or export.",
                        "details": {},
                    }
                )
            missing = missing_design_basis(version.payload or {})
            snapshots.append({"id": "well_design_basis", "missing": missing})
            if missing:
                findings.append(
                    {
                        "rule_key": "well_design_evidence_incomplete",
                        "severity": "error",
                        "message": "Required discipline bases have not been supplied with source references. A reference alone does not establish engineering adequacy.",
                        "details": {"missing": missing},
                    }
                )
        for engine_run_id, reference in sorted(refs.items()):
            run = (
                await self.session.execute(
                    select(EngineRun).where(
                        EngineRun.id == engine_run_id,
                        EngineRun.org_id == self.org_id,
                    )
                )
            ).scalar_one_or_none()
            if run is None:
                findings.append(
                    {
                        "rule_key": "registered_engine_run_missing",
                        "severity": "error",
                        "message": "The referenced registered-engine run is no longer available in this organization.",
                        "details": {"engine_run_id": engine_run_id},
                    }
                )
                snapshots.append({"id": engine_run_id, "status": "missing"})
                continue
            validate_source_scope(
                run,
                project_id=artifact.project_id,
                well_id=artifact.well_id,
                wellbore_id=artifact.wellbore_id,
                section_id=artifact.section_id,
                operation_id=artifact.operation_id,
            )
            self._verify_engine_content(run)
            if (
                artifact.kind == "program"
                and run.input_source_kind == "program_capacity_scenario"
                and not self._capacity_scenario_matches_revision(artifact, version, run)
            ):
                findings.append(
                    {
                        "rule_key": "capacity_scenario_geometry_stale",
                        "severity": "error",
                        "message": "The generated capacity scenario no longer matches this revision's inputs or generated basis; recalculate before review.",
                        "details": {"engine_run_id": run.id},
                    }
                )
            run_fingerprint = hashlib.sha256(
                json.dumps(
                    {
                        "status": run.status,
                        "engine_key": run.engine_key,
                        "engine_version": run.engine_version,
                        "input_source_kind": run.input_source_kind,
                        "input_source_id": run.input_source_id,
                        "inputs_hash": run.inputs_hash,
                        "outputs_hash": run.outputs_hash,
                        "units": run.units,
                        "assumptions": run.assumptions,
                        "limitations": run.limitations,
                        "is_feasible": run.is_feasible,
                        "constraint_violations": run.constraint_violations or [],
                        "warnings": run.warnings or [],
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            ).hexdigest()
            snapshots.append(
                {
                    "id": run.id,
                    "status": run.status,
                    "outputs_hash": run.outputs_hash,
                    "result_fingerprint": run_fingerprint,
                }
            )
            if reference.get("outputs_hash") != run.outputs_hash:
                findings.append(
                    {
                        "rule_key": "registered_engine_output_hash_changed",
                        "severity": "error",
                        "message": "The referenced engine output hash differs from the source-lineage snapshot.",
                        "details": {
                            "engine_run_id": run.id,
                            "expected_hash": reference.get("outputs_hash"),
                            "actual_hash": run.outputs_hash,
                        },
                    }
                )
            if run.status not in {"succeeded", "succeeded_with_violations"}:
                findings.append(
                    {
                        "rule_key": "registered_engine_run_not_successful",
                        "severity": "error",
                        "message": "The referenced registered-engine run is not in a successful state.",
                        "details": {"engine_run_id": run.id, "status": run.status},
                    }
                )
            violations = list(run.constraint_violations or [])
            error_count = 0
            for index, violation in enumerate(violations):
                severity = violation.get("severity") if isinstance(violation, dict) else None
                if severity not in {"info", "warning", "error"}:
                    severity = "warning"
                if severity == "error":
                    error_count += 1
                name = (
                    violation.get("name", f"constraint_{index + 1}")
                    if isinstance(violation, dict)
                    else f"constraint_{index + 1}"
                )
                message = violation.get("message") if isinstance(violation, dict) else None
                findings.append(
                    {
                        "rule_key": f"engine.{run.engine_key}.{name}",
                        "severity": severity,
                        "message": message or "The registered engine reported a constraint finding.",
                        "details": {
                            "engine_run_id": run.id,
                            "engine_key": run.engine_key,
                            "engine_version": run.engine_version,
                            "outputs_hash": run.outputs_hash,
                            "violation": violation,
                        },
                    }
                )
            if run.is_feasible is False and error_count == 0:
                findings.append(
                    {
                        "rule_key": "registered_engine_infeasible_without_error_detail",
                        "severity": "error",
                        "message": "The registered engine marked this result infeasible but supplied no error-severity constraint detail.",
                        "details": {"engine_run_id": run.id, "outputs_hash": run.outputs_hash},
                    }
                )
            for index, warning in enumerate(run.warnings or []):
                findings.append(
                    {
                        "rule_key": f"engine.{run.engine_key}.warning.{index + 1}",
                        "severity": "warning",
                        "message": str(warning),
                        "details": {
                            "engine_run_id": run.id,
                            "engine_version": run.engine_version,
                            "outputs_hash": run.outputs_hash,
                        },
                    }
                )
        return findings, snapshots

    @staticmethod
    def _engine_row_fingerprint(rows: list[ValidationFinding]) -> str:
        material = [
            {
                "id": row.id,
                "rule_key": row.rule_key,
                "status": row.status,
                "severity": row.severity,
                "message": row.message,
                "details": row.details or {},
                "engine_run_id": row.engine_run_id,
            }
            for row in rows
        ]
        return hashlib.sha256(
            json.dumps(
                material, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
        ).hexdigest()

    async def ensure_validation_current(self, artifact: Artifact, version: ArtifactVersion) -> dict[str, Any]:
        summary = dict(version.validation_summary or {})
        validation = summary.get("validation")
        if not isinstance(validation, dict):
            raise Conflict("validate this exact revision before submission or approval")
        if validation.get("ruleset") != _VALIDATION_RULESETS.get(artifact.kind):
            raise Conflict("the validation ruleset has changed; validate this exact revision again")
        scope = DocumentScope(
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            wellbore_id=artifact.wellbore_id,
            section_id=artifact.section_id,
            operation_id=artifact.operation_id,
        )
        current_lineage = await self._resolve_source_lineage(
            version.payload or {},
            scope,
            stored_lineage=summary.get("source_lineage") or [],
        )
        expected_hash = self._content_hash(
            schema_key=version.schema_key,
            schema_version=version.schema_version,
            payload=version.payload or {},
            source_lineage=current_lineage,
            linked_program=summary.get("linked_program"),
        )
        linked_snapshot = summary.get("linked_program")
        current_linked_state = None
        if linked_snapshot:
            linked_version = await self._get_linked_program_version(linked_snapshot, scope, lock_sources=True)
            current_linked_state = linked_version.state if linked_version else "ineligible"
        current_engine_findings, current_engine_snapshots = await self._engine_validation_data(
            artifact, version, current_lineage, lock_sources=True
        )
        attached_engine_findings = await self.engine_findings(version)
        current_engine_findings.extend(
            {
                "rule_key": row.rule_key,
                "severity": row.severity,
                "message": row.message,
                "details": row.details,
            }
            for row in attached_engine_findings
        )
        if not version.engine_run_ids and not attached_engine_findings:
            current_engine_findings.append(
                {
                    "rule_key": "registered_engine_result_missing",
                    "severity": "warning",
                    "message": "No registered-engine run is attached to this revision.",
                    "details": {},
                }
            )
        attached_fingerprint = self._engine_row_fingerprint(attached_engine_findings)
        if (
            expected_hash != version.content_hash
            or validation.get("content_hash") != version.content_hash
            or validation.get("engine_finding_count") != len(current_engine_findings)
            or validation.get("engine_run_snapshots") != current_engine_snapshots
            or validation.get("attached_engine_findings_fingerprint") != attached_fingerprint
            or validation.get("linked_program_state") != current_linked_state
        ):
            raise Conflict(
                "the revision, source lineage, linked program or registered-engine results changed after validation; validate again",
                details={
                    "validated_content_hash": validation.get("content_hash"),
                    "current_content_hash": version.content_hash,
                    "source_lineage_matches_hash": expected_hash == version.content_hash,
                    "validated_engine_finding_count": validation.get("engine_finding_count"),
                    "current_engine_finding_count": len(current_engine_findings),
                    "validated_linked_program_state": validation.get("linked_program_state"),
                    "current_linked_program_state": current_linked_state,
                },
            )
        if validation.get("state") == "blocked":
            raise ValidationFailed(
                "this revision has blocking validation findings",
                details={"findings": validation.get("findings", [])},
            )
        if version.state not in {"draft", "in_review"}:
            raise Conflict(
                "only a draft or submitted revision can use this lifecycle action",
                details={"state": version.state},
            )
        return validation

    async def submit(self, artifact: Artifact, version: ArtifactVersion, *, actor_id: str) -> ApprovalRequest:
        await self.ensure_validation_current(artifact, version)
        if artifact.current_version != version.version or version.state != "draft":
            raise Conflict(
                "only the current draft revision can be submitted",
                details={
                    "current_version": artifact.current_version,
                    "version": version.version,
                    "state": version.state,
                },
            )
        now = utc_now()
        request = ApprovalRequest(
            org_id=self.org_id,
            kind="engineering_artifact",
            subject_kind="engineering_artifact_version",
            subject_id=version.id,
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            title=f"Review {artifact.kind}: {artifact.title} v{version.version}"[:300],
            description="Independent human review and approval of an immutable engineering artifact revision.",
            request_payload={
                "artifact_id": artifact.id,
                "artifact_version_id": version.id,
                "version": version.version,
                "content_hash": version.content_hash,
                "schema_key": version.schema_key,
                "schema_version": version.schema_version,
            },
            proposed_action="Approve or reject this exact version; later revisions require a separate review.",
            action_level="L4",
            required_role="drilling_supervisor",
            evidence_refs=[
                item.get("id")
                for item in ((version.validation_summary or {}).get("source_lineage") or [])
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            ],
            requested_by=actor_id,
            requested_by_kind="user",
            requested_at=now,
            status="pending",
        )
        version_update = await self.session.execute(
            update(ArtifactVersion)
            .where(
                ArtifactVersion.id == version.id,
                ArtifactVersion.org_id == self.org_id,
                ArtifactVersion.artifact_id == artifact.id,
                ArtifactVersion.state == "draft",
            )
            .values(state="in_review", reviewed_by=None, reviewed_at=None)
            .execution_options(synchronize_session=False)
        )
        if version_update.rowcount != 1:
            raise Conflict("another request submitted this revision first")
        artifact_update = await self.session.execute(
            update(Artifact)
            .where(
                Artifact.id == artifact.id,
                Artifact.org_id == self.org_id,
                Artifact.current_version == version.version,
                Artifact.status == "draft",
            )
            .values(status="in_review", updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if artifact_update.rowcount != 1:
            raise Conflict("the artifact changed before submission could be recorded")
        version.state = "in_review"
        version.reviewed_by = None
        version.reviewed_at = None
        artifact.status = "in_review"
        artifact.updated_at = now
        self.session.add(request)
        await self.session.flush()
        return request

    async def withdraw(
        self,
        artifact: Artifact,
        version: ArtifactVersion,
        *,
        actor_id: str,
        reason: str,
    ) -> ApprovalRequest:
        """Cancel a pending review and return the same immutable revision to draft.

        Prior validation and any review remain on the cancelled request; a fresh validation,
        submission and independent review are required before any later decision.
        """
        if artifact.current_version != version.version or version.state != "in_review":
            raise Conflict("only the current submitted revision can be withdrawn")
        reason = reason.strip()
        if not reason:
            raise ValidationFailed("a written withdrawal reason is required")
        approval = await self._pending_approval(version.id, for_update=True)
        if approval is None:
            raise Conflict("the revision has no pending approval request")
        now = utc_now()
        archived = {
            **(approval.request_payload or {}),
            "withdrawal": {"by": actor_id, "at": now.isoformat(), "reason": reason},
            "withdrawn_validation": (version.validation_summary or {}).get("validation"),
        }
        approval_update = await self.session.execute(
            update(ApprovalRequest)
            .where(
                ApprovalRequest.id == approval.id,
                ApprovalRequest.org_id == self.org_id,
                ApprovalRequest.status == "pending",
            )
            .values(
                status="cancelled",
                decided_by=actor_id,
                decided_at=now,
                decision_note=reason,
                request_payload=archived,
            )
            .execution_options(synchronize_session=False)
        )
        if approval_update.rowcount != 1:
            raise Conflict("the approval request changed before withdrawal")
        summary = dict(version.validation_summary or {})
        summary.pop("validation", None)
        version_update = await self.session.execute(
            update(ArtifactVersion)
            .where(
                ArtifactVersion.id == version.id,
                ArtifactVersion.org_id == self.org_id,
                ArtifactVersion.artifact_id == artifact.id,
                ArtifactVersion.state == "in_review",
                # SQLite ignores SELECT FOR UPDATE. If review committed since our read,
                # abort this transaction rather than overwrite its approval history.
                ArtifactVersion.reviewed_by == version.reviewed_by,
                ArtifactVersion.reviewed_at == version.reviewed_at,
            )
            .values(state="draft", reviewed_by=None, reviewed_at=None, validation_summary=summary)
            .execution_options(synchronize_session=False)
        )
        if version_update.rowcount != 1:
            raise Conflict("the revision changed before withdrawal")
        artifact_update = await self.session.execute(
            update(Artifact)
            .where(
                Artifact.id == artifact.id,
                Artifact.org_id == self.org_id,
                Artifact.current_version == version.version,
                Artifact.status == "in_review",
            )
            .values(status="draft", updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if artifact_update.rowcount != 1:
            raise Conflict("the artifact changed before withdrawal")
        approval.status, approval.decided_by, approval.decided_at = "cancelled", actor_id, now
        approval.decision_note, approval.request_payload = reason, archived
        version.state, version.reviewed_by, version.reviewed_at = "draft", None, None
        version.validation_summary = summary
        artifact.status, artifact.updated_at = "draft", now
        await self.session.flush()
        return approval

    async def review(
        self,
        artifact: Artifact,
        version: ArtifactVersion,
        *,
        actor_id: str,
        notes: str,
    ) -> ApprovalRequest:
        await self.ensure_validation_current(artifact, version)
        if artifact.current_version != version.version or version.state != "in_review":
            raise Conflict(
                "only the current submitted revision can be independently reviewed",
                details={"state": version.state},
            )
        approval = await self._pending_approval(version.id, for_update=True)
        if approval is None:
            raise Conflict("the revision has no pending approval request")
        if actor_id in {version.authored_by, approval.requested_by}:
            raise Conflict(
                "the author/requester cannot perform the independent review",
                details={"author_id": version.authored_by},
            )
        review_notes = notes.strip()
        if not review_notes:
            raise ValidationFailed("independent review notes are required")
        now = utc_now()
        result = await self.session.execute(
            update(ArtifactVersion)
            .where(
                ArtifactVersion.id == version.id,
                ArtifactVersion.org_id == self.org_id,
                ArtifactVersion.artifact_id == artifact.id,
                ArtifactVersion.state == "in_review",
                ArtifactVersion.reviewed_by.is_(None),
                ArtifactVersion.reviewed_at.is_(None),
            )
            .values(reviewed_by=actor_id, reviewed_at=now)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise Conflict("another independent reviewer already reviewed this revision")
        version.reviewed_by = actor_id
        version.reviewed_at = now
        approval.request_payload = {
            **(approval.request_payload or {}),
            "review": {"reviewed_by": actor_id, "reviewed_at": now.isoformat(), "notes": review_notes},
        }
        await self.session.flush()
        return approval

    async def decide(
        self,
        artifact: Artifact,
        version: ArtifactVersion,
        *,
        approval_id: str,
        decision: Literal["approved", "rejected"],
        actor_id: str,
        note: str,
    ) -> ApprovalRequest:
        await self.ensure_validation_current(artifact, version)
        if artifact.current_version != version.version or version.state != "in_review":
            raise Conflict(
                "only the current submitted revision can be decided", details={"state": version.state}
            )
        approval = await self._pending_approval(version.id, for_update=True)
        if approval is None or approval.id != approval_id:
            raise NotFound(f"pending approval {approval_id!r} not found for this revision")
        if approval.status != "pending":
            raise Conflict("approval request has already been decided", details={"status": approval.status})
        review = (approval.request_payload or {}).get("review") or {}
        if (
            version.reviewed_by is None
            or version.reviewed_at is None
            or review.get("reviewed_by") != version.reviewed_by
        ):
            raise Conflict("an independent review must be recorded before approval or rejection")
        if actor_id in {version.authored_by, approval.requested_by, version.reviewed_by}:
            raise Conflict(
                "the author, submitter and reviewer must not decide their own review",
                details={"author_id": version.authored_by, "reviewer_id": version.reviewed_by},
            )
        decision_note = note.strip()
        if not decision_note:
            raise ValidationFailed("a written approval or rejection decision is required")
        now = utc_now()
        approval_update = await self.session.execute(
            update(ApprovalRequest)
            .where(
                ApprovalRequest.id == approval.id,
                ApprovalRequest.org_id == self.org_id,
                ApprovalRequest.status == "pending",
            )
            .values(status=decision, decided_by=actor_id, decided_at=now, decision_note=decision_note)
            .execution_options(synchronize_session=False)
        )
        if approval_update.rowcount != 1:
            raise Conflict("approval request was decided concurrently")
        version_values: dict[str, Any] = {"state": decision}
        if decision == "approved":
            version_values.update(approved_by=actor_id, approved_at=now, approval_request_id=approval.id)
        version_update = await self.session.execute(
            update(ArtifactVersion)
            .where(
                ArtifactVersion.id == version.id,
                ArtifactVersion.org_id == self.org_id,
                ArtifactVersion.artifact_id == artifact.id,
                ArtifactVersion.state == "in_review",
                ArtifactVersion.reviewed_by == version.reviewed_by,
                ArtifactVersion.reviewed_at.is_not(None),
            )
            .values(**version_values)
            .execution_options(synchronize_session=False)
        )
        if version_update.rowcount != 1:
            raise Conflict("the submitted revision changed before the decision could be recorded")
        artifact_update = await self.session.execute(
            update(Artifact)
            .where(
                Artifact.id == artifact.id,
                Artifact.org_id == self.org_id,
                Artifact.current_version == version.version,
                Artifact.status == "in_review",
            )
            .values(status=decision, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if artifact_update.rowcount != 1:
            raise Conflict("the artifact changed before the decision could be recorded")
        approval.status = decision
        approval.decided_by = actor_id
        approval.decided_at = now
        approval.decision_note = decision_note
        version.state = decision
        if decision == "approved":
            prior_approved = list(
                (
                    await self.session.execute(
                        select(ArtifactVersion)
                        .where(
                            ArtifactVersion.org_id == self.org_id,
                            ArtifactVersion.artifact_id == artifact.id,
                            ArtifactVersion.state == "approved",
                            ArtifactVersion.id != version.id,
                        )
                        .with_for_update()
                    )
                )
                .scalars()
                .all()
            )
            for old in prior_approved:
                # Only lifecycle metadata changes. The approved payload and content hash are never edited.
                old.state = "superseded"
            version.approved_by = actor_id
            version.approved_at = now
            version.approval_request_id = approval.id
        artifact.status = decision
        artifact.updated_at = now
        await self.session.flush()
        return approval

    async def linked_program_state(
        self, version: ArtifactVersion
    ) -> tuple[dict[str, Any] | None, str | None]:
        snapshot = (version.validation_summary or {}).get("linked_program")
        if not isinstance(snapshot, dict):
            return None, None
        artifact = await self.get(version.artifact_id)
        scope = DocumentScope(
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            wellbore_id=artifact.wellbore_id,
            section_id=artifact.section_id,
            operation_id=artifact.operation_id,
        )
        return snapshot, await self._historical_program_state(snapshot, scope)

    async def linked_program_eligibility(self, version: ArtifactVersion) -> tuple[str | None, str | None]:
        """Observational status only; mutations recheck eligibility under source locks."""
        snapshot = (version.validation_summary or {}).get("linked_program")
        if not isinstance(snapshot, dict):
            return None, None
        procedure = await self.get(version.artifact_id)
        scope = DocumentScope(
            project_id=procedure.project_id,
            well_id=procedure.well_id,
            wellbore_id=procedure.wellbore_id,
            section_id=procedure.section_id,
            operation_id=procedure.operation_id,
        )
        historical = await self._historical_program_state(snapshot, scope)
        if historical in {"missing", "corrupt", "scope_mismatch"}:
            return "ineligible", historical
        if historical != "approved":
            return "ineligible", "program_not_approved"
        artifact = (
            await self.session.execute(
                select(Artifact)
                .where(
                    Artifact.id == snapshot.get("artifact_id"),
                    Artifact.org_id == self.org_id,
                    Artifact.kind == "program",
                )
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if artifact is None:
            return "ineligible", "missing"
        if artifact.current_version != snapshot.get("version"):
            return "ineligible", "revision_not_current"
        if artifact.status != "approved":
            return "ineligible", "program_not_approved"
        eligible = await self._get_linked_program_version(snapshot, scope)
        return ("eligible", None) if eligible else ("ineligible", "source_stale_or_integrity_unverified")

    async def approval_history_for_version(self, version: ArtifactVersion) -> list[ApprovalRequest]:
        """Return this tenant's complete review history for the exact revision."""
        return list(
            (
                await self.session.execute(
                    select(ApprovalRequest)
                    .where(
                        ApprovalRequest.org_id == self.org_id,
                        ApprovalRequest.kind == "engineering_artifact",
                        ApprovalRequest.subject_kind == "engineering_artifact_version",
                        ApprovalRequest.subject_id == version.id,
                    )
                    .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id.desc())
                )
            )
            .scalars()
            .all()
        )

    async def approval_for_version(self, version: ArtifactVersion) -> ApprovalRequest | None:
        """Return the latest review/decision request attached to this exact immutable revision."""
        return (
            await self.session.execute(
                select(ApprovalRequest)
                .where(
                    ApprovalRequest.org_id == self.org_id,
                    ApprovalRequest.kind == "engineering_artifact",
                    ApprovalRequest.subject_kind == "engineering_artifact_version",
                    ApprovalRequest.subject_id == version.id,
                )
                .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def engine_findings(self, version: ArtifactVersion) -> list[ValidationFinding]:
        return list(
            (
                await self.session.execute(
                    select(ValidationFinding)
                    .where(
                        ValidationFinding.org_id == self.org_id,
                        ValidationFinding.artifact_version_id == version.id,
                        ValidationFinding.engine_run_id.is_not(None),
                    )
                    .order_by(ValidationFinding.created_at, ValidationFinding.id)
                )
            )
            .scalars()
            .all()
        )

    async def _version_number(self, artifact_id: str, version_number: int) -> ArtifactVersion | None:
        return (
            await self.session.execute(
                select(ArtifactVersion).where(
                    ArtifactVersion.org_id == self.org_id,
                    ArtifactVersion.artifact_id == artifact_id,
                    ArtifactVersion.version == version_number,
                )
            )
        ).scalar_one_or_none()

    async def _pending_approval(self, version_id: str, *, for_update: bool = False) -> ApprovalRequest | None:
        statement = select(ApprovalRequest).where(
            ApprovalRequest.org_id == self.org_id,
            ApprovalRequest.kind == "engineering_artifact",
            ApprovalRequest.subject_kind == "engineering_artifact_version",
            ApprovalRequest.subject_id == version_id,
            ApprovalRequest.status == "pending",
        )
        if for_update:
            statement = statement.with_for_update()
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def _engine_finding_count(self, version_id: str) -> int:
        findings = await self.engine_findings_for_version(version_id)
        return len(findings)

    async def engine_findings_for_version(self, version_id: str) -> list[ValidationFinding]:
        return list(
            (
                await self.session.execute(
                    select(ValidationFinding).where(
                        ValidationFinding.org_id == self.org_id,
                        ValidationFinding.artifact_version_id == version_id,
                        ValidationFinding.engine_run_id.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )

    async def _resolve_program_link(
        self,
        version_id: str | None,
        *,
        expected_scope: DocumentScope,
    ) -> dict[str, Any] | None:
        if version_id is None:
            return None
        linked = (
            await self.session.execute(
                select(ArtifactVersion, Artifact)
                .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
                .where(
                    ArtifactVersion.id == version_id,
                    ArtifactVersion.org_id == self.org_id,
                    Artifact.org_id == self.org_id,
                    Artifact.kind == "program",
                )
            )
        ).one_or_none()
        if linked is None:
            raise NotFound(f"approved drilling-program revision {version_id!r} not found")
        linked_version, linked_artifact = linked
        if not self._program_scope_applies(linked_artifact, expected_scope):
            raise ValidationFailed(
                "the linked program's scope does not cover the procedure scope",
                details={"program_id": linked_artifact.id},
            )
        if linked_version.state != "approved":
            raise Conflict(
                "a controlled procedure can link only to an approved drilling-program revision",
                details={"version_id": linked_version.id, "state": linked_version.state},
            )
        current = await self._get_linked_program_version(
            {
                "artifact_id": linked_artifact.id,
                "version_id": linked_version.id,
                "content_hash": linked_version.content_hash,
            },
            expected_scope,
            lock_sources=True,
        )
        if current is None:
            raise Conflict(
                "the linked program is not the current approved revision, or its source basis is stale"
            )
        return {
            "artifact_id": linked_artifact.id,
            "version_id": linked_version.id,
            "version": linked_version.version,
            "title": linked_artifact.title,
            "code": linked_artifact.code,
            "content_hash": linked_version.content_hash,
            "state_at_link": linked_version.state,
            "linked_at": utc_now().isoformat(),
        }

    @staticmethod
    def _program_scope_applies(program: Artifact, procedure_scope: DocumentScope) -> bool:
        # A program can cover a narrower procedure, never the reverse or another branch.
        # A missing procedure dimension is not evidence of applicability to a scoped program.
        return all(
            getattr(program, field) is None or getattr(program, field) == getattr(procedure_scope, field)
            for field in ("project_id", "well_id", "wellbore_id", "section_id", "operation_id")
        )

    async def _historical_program_state(self, snapshot: dict[str, Any], scope: DocumentScope) -> str:
        """Resolve the exact tenant-scoped historical identity without demanding freshness.

        The stored fingerprint checks the revision and its recorded lineage; it does not
        assert that referenced sources are still available/current or tamper-proof.
        """
        version_id, artifact_id = snapshot.get("version_id"), snapshot.get("artifact_id")
        if not isinstance(version_id, str) or not isinstance(artifact_id, str):
            return "corrupt"
        row = (
            await self.session.execute(
                select(ArtifactVersion, Artifact)
                .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
                .where(
                    ArtifactVersion.id == version_id,
                    ArtifactVersion.artifact_id == artifact_id,
                    ArtifactVersion.org_id == self.org_id,
                    Artifact.org_id == self.org_id,
                    Artifact.kind == "program",
                )
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
        if row is None:
            return "missing"
        version, artifact = row
        if not self._program_scope_applies(artifact, scope):
            return "scope_mismatch"
        summary = version.validation_summary or {}
        if not isinstance(summary, dict):
            return "corrupt"
        try:
            expected = self._content_hash(
                schema_key=version.schema_key,
                schema_version=version.schema_version,
                payload=version.payload or {},
                source_lineage=summary.get("source_lineage") or [],
                linked_program=summary.get("linked_program"),
            )
            if (
                SCHEMA_KEYS.get("program") != (version.schema_key, version.schema_version)
                or summary.get("linked_program")
                or not version.content_hash
                or version.content_hash != snapshot.get("content_hash")
                or expected != version.content_hash
            ):
                return "corrupt"
        except (TypeError, ValueError):
            return "corrupt"
        return version.state

    async def _get_linked_program_version(
        self,
        snapshot: dict[str, Any],
        scope: DocumentScope,
        *,
        lock_sources: bool = False,
    ) -> ArtifactVersion | None:
        version_id = snapshot.get("version_id")
        artifact_id = snapshot.get("artifact_id")
        if not isinstance(version_id, str) or not isinstance(artifact_id, str):
            return None
        if lock_sources:
            # PostgreSQL locks the program artifact; SQLite requires an explicit write to
            # serialize against a competing revision. No engineering fields are modified.
            from drillai.engineering.architecture import _sqlite_write_lock

            await _sqlite_write_lock(self.session, Artifact, self.org_id, artifact_id)
        statement = (
            select(ArtifactVersion, Artifact)
            .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
            .where(
                ArtifactVersion.id == version_id,
                ArtifactVersion.artifact_id == artifact_id,
                ArtifactVersion.org_id == self.org_id,
                Artifact.org_id == self.org_id,
                Artifact.kind == "program",
            )
            .execution_options(populate_existing=True)
        )
        if lock_sources:
            statement = statement.with_for_update(of=Artifact)
        result = (await self.session.execute(statement)).one_or_none()
        if result is None:
            return None
        linked_version, linked_artifact = result
        if (
            linked_version.content_hash != snapshot.get("content_hash")
            or linked_version.version != linked_artifact.current_version
            or linked_artifact.status != "approved"
            or linked_version.state != "approved"
            or not self._program_scope_applies(linked_artifact, scope)
        ):
            return None
        try:
            # A program must not contain a linked program. Verify its own immutable
            # payload and all referenced engine/document records before trusting it.
            if (linked_version.validation_summary or {}).get("linked_program"):
                return None
            integrity = await self.verify_revision_integrity(linked_artifact, linked_version)
            findings, _ = await self._engine_validation_data(
                linked_artifact,
                linked_version,
                integrity["source_lineage"],
                lock_sources=lock_sources,
            )
            stale = {
                "capacity_scenario_geometry_stale",
                "well_design_snapshot_stale",
                "well_design_evidence_incomplete",
                "architecture_snapshot_stale",
                "topology_snapshot_stale",
            }
            if any(finding.get("rule_key") in stale for finding in findings):
                return None
        except (Conflict, NotFound, ValidationFailed, KeyError, TypeError, ValueError):
            return None
        return linked_version

    async def _validate_product_scope(self, kind: str, payload: dict[str, Any], scope: Any) -> None:
        """Resolve every explicit well-section reference; never trust client-supplied IDs by shape."""
        if kind != "program":
            return
        resolver = DocumentScopeResolver(self.session, org_id=self.org_id)
        snapshot = payload.get("design_snapshot")
        architecture_snapshot = payload.get("architecture_snapshot")
        if (
            any(
                item.get("topic") == "architecture_capacity_scenario"
                for item in payload.get("design_basis") or []
            )
            and not architecture_snapshot
        ):
            raise ValidationFailed(
                "architecture capacity basis requires its exact architecture revision snapshot"
            )
        if architecture_snapshot and not snapshot:
            raise ValidationFailed("architecture capacity basis requires a well-design snapshot")
        topology_snapshot = payload.get("topology_snapshot")
        if topology_snapshot:
            if not architecture_snapshot or not scope.wellbore_id or scope.section_id is not None:
                raise ValidationFailed("a topology binding requires the wellbore-wide architecture-linked design")
            # Validate the client-supplied exact hash and current scoped chain before persisting.
            from types import SimpleNamespace
            candidate = SimpleNamespace(payload=payload)
            scoped = SimpleNamespace(well_id=scope.well_id, wellbore_id=scope.wellbore_id, project_id=scope.project_id)
            if not await self._topology_snapshot_current(scoped, candidate, lock_sources=True):
                raise Conflict("topology binding is stale, invalid or outside the linked architecture and wellbore")

        if snapshot and (scope.wellbore_id != snapshot.get("wellbore_id") or scope.section_id is not None):
            raise ValidationFailed("a well-design snapshot requires the matching wellbore-wide program scope")
        allowed_sources: set[int] = set()
        for section in payload.get("sections") or []:
            for key in (
                "hole_diameter",
                "planned_md_from",
                "planned_md_to",
                "mud_density_min",
                "mud_density_max",
            ):
                quantity = section.get(key)
                if isinstance(quantity, dict) and quantity.get("source_kind") == "well_section":
                    if not snapshot or quantity.get("source_ref") != section.get("section_id"):
                        raise ValidationFailed(
                            "a well-section quantity must refer to its own section and a design snapshot"
                        )
                    allowed_sources.add(id(quantity))

        def check_sources(node: Any) -> None:
            if isinstance(node, dict):
                if node.get("source_kind") == "well_section" and id(node) not in allowed_sources:
                    raise ValidationFailed(
                        "well-section source is only supported for declared section geometry and mud bounds"
                    )
                for item in node.values():
                    check_sources(item)
            elif isinstance(node, list):
                for item in node:
                    check_sources(item)

        check_sources(payload)
        if snapshot and snapshot.get("section_ids") != [
            s.get("section_id") for s in payload.get("sections") or []
        ]:
            raise ValidationFailed(
                "well-design snapshot section identities must match the program sections in order"
            )
        seen: set[str] = set()
        for section in payload.get("sections") or []:
            section_id = section.get("section_id") if isinstance(section, dict) else None
            if not section_id:
                continue
            if section_id in seen:
                raise ValidationFailed(
                    "a drilling-program revision cannot repeat a well-section identity",
                    details={"section_id": section_id},
                )
            seen.add(section_id)
            if scope.section_id and section_id != scope.section_id:
                raise ValidationFailed(
                    "a section-scoped engineering artifact cannot reference a different section",
                    details={"artifact_section_id": scope.section_id, "payload_section_id": section_id},
                )
            await resolver.resolve(
                DocumentScope(
                    project_id=scope.project_id,
                    well_id=scope.well_id,
                    wellbore_id=scope.wellbore_id,
                    section_id=section_id,
                )
            )

    async def _resolve_source_lineage(
        self,
        payload: dict[str, Any],
        scope: DocumentScope,
        *,
        stored_lineage: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        # Existing revisions have a narrower legacy lineage and must retain their original content
        # hash. New revisions bind the complete engine basis; v3 revalidation fingerprints legacy runs.
        legacy_ids = {
            item.get("id")
            for item in (stored_lineage or [])
            if isinstance(item, dict)
            and item.get("kind") == "engine_run"
            and "record_fingerprint" not in item
        }
        refs: set[tuple[str, str]] = set()

        def walk(value: Any) -> None:
            if isinstance(value, dict):
                kind = value.get("kind")
                identifier = value.get("id")
                if kind in {"document", "engine_run"} and isinstance(identifier, str):
                    refs.add((kind, identifier))
                source_kind = value.get("source_kind")
                source_ref = value.get("source_ref")
                if source_kind == "source_document" and isinstance(source_ref, str):
                    refs.add(("document", source_ref))
                elif source_kind == "engine_run" and isinstance(source_ref, str):
                    refs.add(("engine_run", source_ref))
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(payload)
        resolved: list[dict[str, Any]] = []
        for kind, identifier in sorted(refs):
            if kind == "document":
                match = (
                    await self.session.execute(
                        select(Document, RawArtifact)
                        .outerjoin(RawArtifact, RawArtifact.id == Document.raw_artifact_id)
                        .where(
                            Document.id == identifier,
                            Document.org_id == self.org_id,
                            document_not_quarantined_condition(Document, RawArtifact),
                        )
                    )
                ).one_or_none()
                if match is None:
                    raise NotFound(f"source document {identifier!r} not found or quarantined")
                document, raw = match
                if raw is None:
                    raise ValidationFailed(
                        "a metadata-only document cannot be used as engineering evidence",
                        details={"document_id": identifier},
                    )
                validate_source_scope(
                    document,
                    project_id=scope.project_id,
                    well_id=scope.well_id,
                    wellbore_id=scope.wellbore_id,
                    section_id=scope.section_id,
                    operation_id=scope.operation_id,
                )
                resolved.append(
                    {
                        "kind": "document",
                        "id": document.id,
                        "raw_artifact_id": raw.id,
                        "sha256": raw.sha256,
                        "scope": {
                            "project_id": document.project_id,
                            "well_id": document.well_id,
                            "wellbore_id": document.wellbore_id,
                            "section_id": document.section_id,
                            "operation_id": document.operation_id,
                        },
                    }
                )
            else:
                row = (
                    await self.session.execute(
                        select(EngineRun).where(EngineRun.id == identifier, EngineRun.org_id == self.org_id)
                    )
                ).scalar_one_or_none()
                if row is None:
                    raise NotFound(f"source engine run {identifier!r} not found")
                if row.status != "succeeded":
                    raise ValidationFailed(
                        "only successful registered-engine runs can support an authored quantity",
                        details={"engine_run_id": identifier, "status": row.status},
                    )
                self._verify_engine_content(row)
                validate_source_scope(
                    row,
                    project_id=scope.project_id,
                    well_id=scope.well_id,
                    wellbore_id=scope.wellbore_id,
                    section_id=scope.section_id,
                    operation_id=scope.operation_id,
                )
                resolved.append(
                    {
                        "kind": "engine_run",
                        "id": row.id,
                        "engine_key": row.engine_key,
                        "engine_version": row.engine_version,
                        "outputs_hash": row.outputs_hash,
                        **(
                            {}
                            if row.id in legacy_ids
                            else {"record_fingerprint": self._engine_record_fingerprint(row)}
                        ),
                        "scope": {
                            "project_id": row.project_id,
                            "well_id": row.well_id,
                            "wellbore_id": row.wellbore_id,
                            "section_id": row.section_id,
                            "operation_id": row.operation_id,
                        },
                    }
                )
        return resolved

    @staticmethod
    def _content_hash(
        *,
        schema_key: str,
        schema_version: int,
        payload: dict[str, Any],
        source_lineage: list[dict[str, Any]],
        linked_program: dict[str, Any] | None,
    ) -> str:
        canonical = json.dumps(
            {
                "schema_key": schema_key,
                "schema_version": schema_version,
                "payload": payload,
                "source_lineage": source_lineage,
                "linked_program": linked_program,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
