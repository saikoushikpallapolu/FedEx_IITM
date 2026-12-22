from __future__ import annotations

from typing import Any

import networkx as nx

from .schemas import DependencyEdge, DependencyGraphSnapshot, DependencyNode


class DependencyGraphManager:
    def __init__(self, snapshot: DependencyGraphSnapshot | dict[str, Any] | None = None) -> None:
        self.graph = nx.DiGraph()
        if snapshot:
            self.import_snapshot(snapshot)

    def add_component(self, component: str) -> None:
        self.graph.add_node(component)

    def add_dependency(
        self,
        source: str,
        target: str,
        *,
        evidence_ids: list[str] | None = None,
        status: str = "CONFIRMED",
        evidence_source: str | None = None,
    ) -> None:
        self.add_component(source)
        self.add_component(target)
        self.graph.add_edge(
            source,
            target,
            status=status.upper(),
            source_evidence_ids=list(evidence_ids or []),
            evidence_source=evidence_source,
            direction="upstream_to_downstream",
        )

    def upstream(self, component: str) -> list[str]:
        return list(self.graph.predecessors(component)) if component in self.graph else []

    def downstream(self, component: str) -> list[str]:
        return list(self.graph.successors(component)) if component in self.graph else []

    def find_paths(self, source: str, target: str) -> list[list[str]]:
        if source not in self.graph or target not in self.graph:
            return []
        try:
            return [list(path) for path in nx.all_simple_paths(self.graph, source, target)]
        except nx.NetworkXNoPath:
            return []

    def confirmed_paths(self, source: str, target: str) -> list[list[str]]:
        confirmed = nx.DiGraph()
        confirmed.add_nodes_from(self.graph.nodes)
        for u, v, data in self.graph.edges(data=True):
            if str(data.get("status", "")).upper() == "CONFIRMED":
                confirmed.add_edge(u, v)
        if source not in confirmed or target not in confirmed:
            return []
        try:
            return [list(path) for path in nx.all_simple_paths(confirmed, source, target)]
        except nx.NetworkXNoPath:
            return []

    def snapshot(self) -> DependencyGraphSnapshot:
        nodes = [DependencyNode(id=str(node)) for node in self.graph.nodes]
        edges: list[DependencyEdge] = []
        for source, target, data in self.graph.edges(data=True):
            edges.append(
                DependencyEdge(
                    source_component=str(source),
                    target_component=str(target),
                    direction=str(data.get("direction", "upstream_to_downstream")),
                    evidence_source=data.get("evidence_source"),
                    source_evidence_ids=list(data.get("source_evidence_ids", [])),
                    status=str(data.get("status", "ASSUMED")).upper(),
                )
            )
        return DependencyGraphSnapshot(nodes=nodes, edges=edges)

    def export_json(self) -> dict[str, Any]:
        return self.snapshot().model_dump(mode="json")

    def import_snapshot(self, snapshot: DependencyGraphSnapshot | dict[str, Any]) -> None:
        parsed = snapshot if isinstance(snapshot, DependencyGraphSnapshot) else DependencyGraphSnapshot.model_validate(snapshot)
        self.graph.clear()
        for node in parsed.nodes:
            self.add_component(node.id)
        for edge in parsed.edges:
            status = "CONFIRMED" if edge.status.upper() == "CONFIRMED" else "ASSUMED"
            self.add_dependency(
                edge.source_component,
                edge.target_component,
                evidence_ids=edge.source_evidence_ids,
                status=status,
                evidence_source=edge.evidence_source,
            )
