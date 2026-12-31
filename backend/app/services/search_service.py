"""Direct (non-agentic) search and graph exploration for the API and UI."""

from __future__ import annotations

from typing import Any

from app.core.container import Container
from app.core.errors import NotFoundError, ValidationFailed
from app.graph.schema import RelationType
from app.schemas.search import (
    ConnectionOut,
    ConnectionPath,
    ConnectionStep,
    EntityDetail,
    EntityOut,
    FactSource,
    GraphFact,
    GraphStats,
    SearchRequest,
    SearchResponse,
    SubgraphOut,
)


def _fact(row: dict[str, Any]) -> GraphFact:
    return GraphFact(
        source_id=row.get("source_id"), target_id=row.get("target_id"),
        source=row["source"], source_type=row["source_type"], relationship=row["relationship"], target=row["target"],
        target_type=row["target_type"], evidence=row.get("evidence"), chunk_ids=list(row.get("chunk_ids") or []),
        document_ids=list(row.get("document_ids") or []), manual=bool(row.get("manual")),
    )


def _step(row: dict[str, Any], passages: dict[str, dict[str, Any]]) -> ConnectionStep:
    """A fact of a connection with the passage that states it; of several passages, the one its evidence is from."""
    evidence = " ".join((row.get("evidence") or "").split())
    found = [passages[c] for c in row.get("chunk_ids") or [] if c in passages]
    found.sort(key=lambda p: evidence not in " ".join(p["text"].split()))
    return ConnectionStep(**_fact(row).model_dump(), stated_in=FactSource(**found[0]) if found else None)


MAX_CONNECTIONS = 10


class SearchService:
    def __init__(self, container: Container) -> None:
        self.container = container
        self.reader = container.reader

    async def search(self, tenant_id: str, request: SearchRequest) -> SearchResponse:
        from app.retrieval.query_parsing import expected_answer_type, relation_hints

        filters = request.filters.model_dump(exclude_none=True) if request.filters else None
        result = await self.container.retrieval.retrieve(
            request.strategy, request.query, tenant_id, top_k=request.top_k, filters=filters, rerank=request.rerank,
            relations=relation_hints(request.query), answer_type=expected_answer_type(request.query),
        )
        return SearchResponse(
            query=request.query, strategy=result.strategy, chunks=result.chunks, facts=result.facts,
            linked_entities=[e.model_dump() for e in result.linked_entities], cypher=result.cypher,
            latency_ms=result.latency_ms, cached=result.cached,
        )

    async def stats(self, tenant_id: str) -> GraphStats:
        return GraphStats(**await self.reader.stats(tenant_id))

    async def entities(self, tenant_id: str, q: str | None, types: list[str] | None, limit: int, offset: int) -> list[EntityOut]:
        rows = await self.reader.search_entities(tenant_id, q, types, limit, offset)
        return [EntityOut(**r) for r in rows]

    async def _entity(self, tenant_id: str, entity_id: str) -> dict[str, Any]:
        row = await self.reader.entity(tenant_id, entity_id)
        if row is None:
            raise NotFoundError("Entity not found", code="ENTITY_NOT_FOUND")
        return row

    async def connection(self, tenant_id: str, source_id: str, target_id: str, max_hops: int) -> ConnectionOut:
        """How two entities are connected: the shortest chains of facts between them."""
        if source_id == target_id:
            raise ValidationFailed("Choose two different entities", code="SAME_ENTITY")
        source = EntityOut(**await self._entity(tenant_id, source_id))
        target = EntityOut(**await self._entity(tenant_id, target_id))
        rows = await self.reader.connections(tenant_id, source_id, target_id, max_hops)
        # All are equally short. Chains of exact facts come before vague ones ("is related to").
        rows.sort(key=lambda r: (sum(s["relationship"] == RelationType.RELATED_TO for s in r["steps"]),
                                 sum(not s.get("evidence") for s in r["steps"]), [n["name"] for n in r["nodes"]]))
        shown = rows[:MAX_CONNECTIONS]
        chunk_ids = dict.fromkeys(c for r in shown for s in r["steps"] for c in (s.get("chunk_ids") or [])[:5])
        passages = {p["chunk_id"]: p for p in await self.reader.chunks_by_ids(tenant_id, list(chunk_ids))}
        paths = [ConnectionPath(nodes=[EntityOut(**n) for n in r["nodes"]], steps=[_step(s, passages) for s in r["steps"]])
                 for r in shown]
        return ConnectionOut(source=source, target=target, connected=bool(paths), max_hops=max_hops, total=len(rows),
                             hops=len(paths[0].steps) if paths else None, paths=paths)

    async def entity_detail(self, tenant_id: str, entity_id: str) -> EntityDetail:
        row = await self._entity(tenant_id, entity_id)
        rels = await self.reader.subgraph(tenant_id, entity_id, None, 200)
        neighbors: dict[str, EntityOut] = {}
        for r in rels:
            for nid, name, etype in ((r["source_id"], r["source"], r["source_type"]), (r["target_id"], r["target"], r["target_type"])):
                if nid != entity_id:
                    neighbors.setdefault(nid, EntityOut(id=nid, name=name, type=etype))
        sources = await self.reader.entity_sources(tenant_id, entity_id)
        return EntityDetail(entity=EntityOut(**row), relationships=[_fact(r) for r in rels],
                            neighbors=list(neighbors.values()), sources=sources)

    async def subgraph(self, tenant_id: str, entity_id: str | None, types: list[str] | None, limit: int, depth: int) -> SubgraphOut:
        rows = await self.reader.subgraph(tenant_id, entity_id, types, limit, depth)
        nodes: dict[str, EntityOut] = {}
        for r in rows:
            nodes.setdefault(r["source_id"], EntityOut(id=r["source_id"], name=r["source"], type=r["source_type"]))
            nodes.setdefault(r["target_id"], EntityOut(id=r["target_id"], name=r["target"], type=r["target_type"]))
        for node in nodes.values():
            node.degree = sum(1 for r in rows if node.id in (r["source_id"], r["target_id"]))
        return SubgraphOut(nodes=list(nodes.values()), edges=[_fact(r) for r in rows])
