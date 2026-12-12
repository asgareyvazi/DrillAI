"""Bounded, explicitly declared flow connectivity. This is not a pressure solver.

A structurally connected graph does not verify port geometry, equipment losses or field truth.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from drillai.engineering.bha import RevisionRef


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class FlowNode(_Model):
    node_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    kind: Literal["pump_discharge", "return", "junction", "tool_port", "bit_plenum"]
    md_si: float = Field(ge=0)
    basis: str = Field(min_length=1, max_length=500)


class FlowEdge(_Model):
    edge_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    from_node: str = Field(min_length=1, max_length=64)
    to_node: str = Field(min_length=1, max_length=64)
    kind: Literal["internal", "tool_passage", "annulus", "nozzle", "declared_connection"]
    geometry_id: str = Field(min_length=1, max_length=130)
    basis: str = Field(min_length=1, max_length=500)
    area_si: float | None = Field(default=None, gt=0, description="Explicit nozzle or connection area, m2")

    @model_validator(mode="after")
    def explicit_edge(self) -> FlowEdge:
        if not self.basis.strip():
            raise ValueError("every edge requires a declared basis")
        if self.from_node == self.to_node:
            raise ValueError("an edge must connect different nodes")
        if self.kind in {"nozzle", "declared_connection", "tool_passage"} and self.area_si is None:
            raise ValueError("tool passage, nozzle and declared connection require an explicit area")
        if self.kind in {"internal", "annulus"} and self.area_si is not None:
            raise ValueError("internal and annular geometry comes only from the referenced architecture")
        return self


class FlowTopology(_Model):
    architecture: RevisionRef
    bha: RevisionRef
    nodes: list[FlowNode] = Field(min_length=2, max_length=500)
    edges: list[FlowEdge] = Field(min_length=1, max_length=800)
    basis: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def graph(self) -> FlowTopology:
        if not self.basis.strip() or any(not n.basis.strip() for n in self.nodes):
            raise ValueError("node and topology bases must be declared")
        ids = {n.node_id for n in self.nodes}
        if len(ids) != len(self.nodes) or len({e.edge_id for e in self.edges}) != len(self.edges):
            raise ValueError("node and edge identities must be unique")
        sources = [n for n in self.nodes if n.kind == "pump_discharge"]
        sinks = [n for n in self.nodes if n.kind == "return"]
        if len(sources) != 1 or len(sinks) != 1 or sources[0].md_si != 0 or sinks[0].md_si != 0:
            raise ValueError("exactly one surface pump and one surface return at MD zero are required")
        adjacent: dict[str, list[str]] = defaultdict(list)
        indegree = dict.fromkeys(ids, 0)
        outdegree = dict.fromkeys(ids, 0)
        pairs = set()
        for edge in self.edges:
            if edge.from_node not in ids or edge.to_node not in ids:
                raise ValueError("edge endpoints must refer to existing nodes")
            identity = (edge.from_node, edge.to_node, edge.kind, edge.geometry_id)
            if identity in pairs:
                raise ValueError("duplicate passage edge")
            pairs.add(identity)
            adjacent[edge.from_node].append(edge.to_node)
            indegree[edge.to_node] += 1
            outdegree[edge.from_node] += 1
        source, sink = sources[0].node_id, sinks[0].node_id
        if (
            indegree[source]
            or outdegree[sink]
            or any((n != source and not indegree[n]) or (n != sink and not outdegree[n]) for n in ids)
        ):
            raise ValueError("all nodes must connect from pump to return with correctly directed boundaries")
        pending = deque(n for n in ids if indegree[n] == 0)
        visited = 0
        while pending:
            node = pending.popleft()
            visited += 1
            for dest in adjacent[node]:
                indegree[dest] -= 1
                if indegree[dest] == 0:
                    pending.append(dest)
        if visited != len(ids):
            raise ValueError("flow topology contains a cycle or disconnected subgraph")
        return self


def validate_geometry(
    topology: FlowTopology, bha_snapshots: list[dict], physical_components: list[dict], segments: list
) -> None:
    nodes = {n.node_id: n for n in topology.nodes}
    parts = {s["instance"]["component_id"]: s for s in bha_snapshots}
    physical = {p["component_id"]: p for p in physical_components}
    if len(parts) != len(bha_snapshots):
        raise ValueError("BHA component identities must be unique")
    for cid, snapshot in parts.items():
        part = snapshot["instance"]
        product = snapshot["product_snapshot"]["equipment"]
        geo = physical.get(cid)
        if product["id_si"] is None:
            raise ValueError("topology requires an explicit envelope ID matching the physical architecture")
        if (
            not geo
            or geo["kind"]
            != (product["category"] if product["category"] in {"drillpipe", "hwdp", "drillcollar"} else "bha")
            or not all(
                math.isclose(a, b, rel_tol=0, abs_tol=1e-7)
                for a, b in (
                    (part["top_md_si"], geo["from_depth_si"]),
                    (part["bottom_md_si"], geo["to_depth_si"]),
                    (product["od_si"], geo["od_si"]),
                    (product["id_si"], geo["id_si"] or 0),
                )
            )
        ):
            raise ValueError(
                "each BHA instance must match its exact physical component interval and envelope"
            )
    used = []
    for edge in topology.edges:
        start, end = nodes[edge.from_node].md_si, nodes[edge.to_node].md_si
        if edge.kind in {"internal", "tool_passage"}:
            p = parts.get(edge.geometry_id)
            if (
                not p
                or not math.isclose(start, p["instance"]["top_md_si"], abs_tol=1e-7)
                or not math.isclose(end, p["instance"]["bottom_md_si"], abs_tol=1e-7)
            ):
                raise ValueError("internal edge must follow its referenced component top-to-bottom MD")
            category = p["product_snapshot"]["equipment"]["category"]
            straight = category in {"drillpipe", "hwdp", "drillcollar"}
            if (edge.kind == "internal") != straight:
                raise ValueError(
                    "straight tubulars require internal edges; tools require an explicit declared tool passage area"
                )
            used.append(edge.geometry_id)
        elif edge.kind == "annulus":
            if not any(
                s.annulus_id == edge.geometry_id
                and math.isclose(start, s.to_depth_si, abs_tol=1e-7)
                and math.isclose(end, s.from_depth_si, abs_tol=1e-7)
                for s in segments
            ):
                raise ValueError(
                    "annulus edge must follow an exact referenced physical annulus segment bottom-to-top"
                )
        elif edge.kind == "nozzle":
            p = parts.get(edge.geometry_id)
            if (
                not p
                or nodes[edge.from_node].kind != "bit_plenum"
                or nodes[edge.to_node].kind != "tool_port"
                or p["product_snapshot"]["equipment"]["category"] != "bit"
                or not math.isclose(start, end, abs_tol=1e-7)
                or not math.isclose(start, p["instance"]["bottom_md_si"], abs_tol=1e-7)
            ):
                raise ValueError("nozzle edge requires a bit instance and coincident nodes at its bottom MD")
        elif not math.isclose(start, end, abs_tol=1e-7):
            raise ValueError("declared connections must connect nodes at the same MD")
    if sorted(used) != sorted(parts):
        raise ValueError("each BHA instance must have exactly one explicit internal passage edge")
    if not any(e.kind == "nozzle" for e in topology.edges) or not any(
        e.kind == "annulus" for e in topology.edges
    ):
        raise ValueError("an explicit bit nozzle and return annulus passage are required")
