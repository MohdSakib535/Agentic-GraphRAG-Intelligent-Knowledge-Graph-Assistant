"""Parameterised Cypher used by the repository.

Every query is tenant-scoped: nodes are matched with ``tenant_id: $tenant_id``
and relationship types/labels are only ever interpolated from whitelists.
"""

from __future__ import annotations

from app.graph.schema import RelationType

# ------------------------------------------------------------------ writes
UPSERT_DOCUMENT = """
MERGE (d:Document {id: $document_id})
ON CREATE SET d.tenant_id = $tenant_id, d.created_at = datetime()
WITH d WHERE d.tenant_id = $tenant_id
SET d.filename = $filename, d.title = $title, d.file_type = $file_type, d.updated_at = datetime()
RETURN d.id AS id
"""

DELETE_DOCUMENT_CHUNKS = """
MATCH (c:Chunk {tenant_id: $tenant_id, document_id: $document_id})
DETACH DELETE c
"""

WRITE_CHUNKS = """
MATCH (d:Document {id: $document_id, tenant_id: $tenant_id})
UNWIND $chunks AS row
MERGE (c:Chunk {id: row.id})
ON CREATE SET c.tenant_id = $tenant_id
WITH d, c, row WHERE c.tenant_id = $tenant_id
SET c.document_id = $document_id, c.chunk_index = row.chunk_index, c.text = row.text,
    c.token_count = row.token_count, c.page_number = row.page_number, c.page_end = row.page_end,
    c.section = row.section, c.source_filename = row.source_filename,
    c.document_title = row.document_title, c.content_type = coalesce(row.content_type, 'text')
MERGE (d)-[:CONTAINS]->(c)
RETURN count(c) AS written
"""

SET_CHUNK_EMBEDDINGS = """
UNWIND $rows AS row
MATCH (c:Chunk {id: row.id, tenant_id: $tenant_id})
CALL db.create.setNodeVectorProperty(c, 'embedding', row.embedding)
RETURN count(c) AS written
"""

UPSERT_ENTITIES = """
UNWIND $entities AS row
MERGE (e:Entity {id: row.id})
ON CREATE SET e.tenant_id = $tenant_id, e.name = row.name, e.type = row.type,
              e.normalized_name = row.normalized_name, e.description = row.description,
              e.aliases = row.aliases, e.document_ids = [row.document_id], e.created_at = datetime()
ON MATCH SET e.description = CASE WHEN coalesce(e.description, '') = '' THEN row.description ELSE e.description END,
             e.aliases = reduce(acc = coalesce(e.aliases, []), a IN row.aliases |
                                CASE WHEN a IN acc THEN acc ELSE acc + a END)[..25],
             e.document_ids = CASE WHEN row.document_id IN coalesce(e.document_ids, [])
                                   THEN e.document_ids ELSE coalesce(e.document_ids, []) + row.document_id END
WITH e, row WHERE e.tenant_id = $tenant_id
SET e.aliases_text = reduce(s = '', a IN coalesce(e.aliases, []) | s + ' ' + a), e.updated_at = datetime()
// An admin may have re-typed the entity: never re-add the label of the type it no longer has.
FOREACH (_ IN CASE WHEN e.type = row.type THEN [1] ELSE [] END | SET e:{label})
RETURN count(e) AS written
"""

WRITE_MENTIONS = """
UNWIND $mentions AS row
MATCH (c:Chunk {id: row.chunk_id, tenant_id: $tenant_id})
MATCH (e:Entity {id: row.entity_id, tenant_id: $tenant_id})
MERGE (c)-[:MENTIONS]->(e)
RETURN count(*) AS written
"""

UPSERT_RELATIONSHIPS = """
UNWIND $rels AS row
MATCH (s:Entity {id: row.source_id, tenant_id: $tenant_id})
MATCH (t:Entity {id: row.target_id, tenant_id: $tenant_id})
MERGE (s)-[r:{rel_type}]->(t)
ON CREATE SET r.tenant_id = $tenant_id, r.chunk_ids = [], r.document_ids = [], r.evidence = row.evidence,
              r.created_at = datetime()
SET r.chunk_ids = reduce(acc = coalesce(r.chunk_ids, []), c IN row.chunk_ids |
                         CASE WHEN c IN acc THEN acc ELSE acc + c END),
    r.document_ids = CASE WHEN $document_id IN r.document_ids THEN r.document_ids
                          ELSE r.document_ids + $document_id END,
    r.evidence = coalesce(r.evidence, row.evidence)
RETURN count(r) AS written
"""

DELETE_DOCUMENT = """
MATCH (d:Document {id: $document_id, tenant_id: $tenant_id})
OPTIONAL MATCH (d)-[:CONTAINS]->(c:Chunk)
DETACH DELETE c, d
"""

PRUNE_DOCUMENT_RELATIONSHIPS = """
MATCH (s:Entity {tenant_id: $tenant_id})-[r]->(t:Entity {tenant_id: $tenant_id})
WHERE $document_id IN r.document_ids
SET r.document_ids = [x IN r.document_ids WHERE x <> $document_id],
    r.chunk_ids = [x IN r.chunk_ids WHERE NOT x STARTS WITH $chunk_prefix]
WITH r WHERE size(r.document_ids) = 0 AND NOT coalesce(r.manual, false)
DELETE r
"""

PRUNE_DOCUMENT_ENTITIES = """
MATCH (e:Entity {tenant_id: $tenant_id})
WHERE $document_id IN e.document_ids
SET e.document_ids = [x IN e.document_ids WHERE x <> $document_id]
WITH e WHERE size(e.document_ids) = 0 AND NOT ($keep_curated AND coalesce(e.edited, false))
DETACH DELETE e
"""

# After a re-ingestion: curated entities the new version no longer mentions are dropped.
PRUNE_ORPHAN_ENTITIES = """
MATCH (e:Entity {tenant_id: $tenant_id})
WHERE size(coalesce(e.document_ids, [])) = 0
DETACH DELETE e
"""

# ``merged_keys`` ("Type::normalized name") remembers entities an admin renamed or merged away,
# so re-ingesting a document resolves the old surface form to the surviving entity.
FIND_ENTITIES_BY_KEYS = """
MATCH (e:Entity {tenant_id: $tenant_id})
WHERE e.normalized_name IN $keys OR any(k IN coalesce(e.merged_keys, []) WHERE split(k, '::')[1] IN $keys)
UNWIND [k IN [e.type + '::' + e.normalized_name] + coalesce(e.merged_keys, []) WHERE split(k, '::')[1] IN $keys] AS key
RETURN DISTINCT e.id AS id, e.name AS name, split(key, '::')[0] AS type, split(key, '::')[1] AS normalized_name,
       e.description AS description
"""

FIND_ENTITY_CANDIDATES = """
MATCH (e:Entity {tenant_id: $tenant_id, type: $type})
WHERE any(tok IN $tokens WHERE e.normalized_name CONTAINS tok)
RETURN e.id AS id, e.name AS name, e.type AS type, e.normalized_name AS normalized_name,
       e.description AS description
LIMIT $limit
"""

# ------------------------------------------------------------------- reads
# Document-level permissions. Every read receives:
#   $denied          - ids of restricted documents the caller may not see
#   $denied_prefixes - their chunk-id prefixes ("chk_<dochex>_")
# A chunk is visible when its document is not denied; an entity/relationship is visible when at
# least one *visible* document supports it. Free text that may originate from a denied document
# (evidence, descriptions, aliases) is withheld whenever any supporting document is denied.
# Relationships an admin added by hand (``manual``) are visible tenant-wide, except when the question is limited to
# chosen documents ($include_manual = false): no document states them.
def _visible(var: str) -> str:
    return (f"(($include_manual AND coalesce({var}.manual, false)) "
            f"OR any(d IN coalesce({var}.document_ids, []) WHERE NOT d IN $denied))")


def _clean(var: str) -> str:
    return f"none(d IN coalesce({var}.document_ids, []) WHERE d IN $denied)"


def _safe_chunk_ids(var: str) -> str:
    return f"[c IN coalesce({var}.chunk_ids, []) WHERE none(p IN $denied_prefixes WHERE c STARTS WITH p)]"


def _rel_fields(s: str, r: str, t: str) -> dict[str, str]:
    return {
        "source": f"{s}.name", "source_type": f"{s}.type", "relationship": f"type({r})", "target": f"{t}.name",
        "target_type": f"{t}.type", "evidence": f"CASE WHEN {_clean(r)} THEN {r}.evidence END",
        "chunk_ids": _safe_chunk_ids(r),
        "document_ids": f"[d IN coalesce({r}.document_ids, []) WHERE NOT d IN $denied]",
        "source_id": f"{s}.id", "target_id": f"{t}.id", "manual": f"coalesce({r}.manual, false)",
    }


def _rel_columns(s: str = "s", r: str = "r", t: str = "t") -> str:
    return ", ".join(f"{expression} AS {name}" for name, expression in _rel_fields(s, r, t).items())


def _rel_map(r: str) -> str:
    """The same fields as one Cypher map, for relationships read off a path."""
    fields = _rel_fields(f"startNode({r})", r, f"endNode({r})")
    return "{" + ", ".join(f"{name}: {expression}" for name, expression in fields.items()) + "}"


def _entity_columns(e: str = "e") -> str:
    return (
        f"{e}.id AS id, {e}.name AS name, {e}.type AS type, "
        f"CASE WHEN {_clean(e)} THEN {e}.description END AS description"
    )


ENTITY_VISIBLE = _visible("e")
REL_VISIBLE = _visible("r")

_CHUNK_RETURN = """
RETURN node.id AS chunk_id, node.document_id AS document_id, node.text AS text, score,
       node.source_filename AS source_filename, node.page_number AS page_number,
       node.section AS section, node.chunk_index AS chunk_index, node.document_title AS document_title
"""

CHUNK_FILTERS = """
  NOT node.document_id IN $denied
  AND ($document_ids IS NULL OR node.document_id IN $document_ids)
  AND ($filenames IS NULL OR node.source_filename IN $filenames)
  AND ($page_from IS NULL OR node.page_number >= $page_from)
  AND ($page_to IS NULL OR node.page_number <= $page_to)
  AND ($section IS NULL OR toLower(coalesce(node.section, '')) CONTAINS toLower($section))
"""

COUNT_TENANT_CHUNKS = "MATCH (c:Chunk {tenant_id: $tenant_id}) WHERE NOT c.document_id IN $denied RETURN count(c) AS n"

# Exact k-NN restricted to the tenant (used while a tenant's corpus is small).
VECTOR_SEARCH_EXACT = (
    """
MATCH (node:Chunk {tenant_id: $tenant_id})
WHERE node.embedding IS NOT NULL AND """
    + CHUNK_FILTERS
    + """
WITH node, vector.similarity.cosine(node.embedding, $embedding) AS score
ORDER BY score DESC LIMIT $top_k
"""
    + _CHUNK_RETURN
)

# Approximate k-NN through the HNSW index, over-fetching then filtering by tenant.
VECTOR_SEARCH_ANN = (
    """
CALL db.index.vector.queryNodes($index_name, $candidates, $embedding) YIELD node, score
WITH node, score WHERE node.tenant_id = $tenant_id AND """
    + CHUNK_FILTERS
    + """
WITH node, score ORDER BY score DESC LIMIT $top_k
"""
    + _CHUNK_RETURN
)

FULLTEXT_CHUNKS = (
    """
CALL db.index.fulltext.queryNodes($index_name, $query, {limit: $candidates}) YIELD node, score
WITH node, score WHERE node.tenant_id = $tenant_id AND """
    + CHUNK_FILTERS
    + """
WITH node, score ORDER BY score DESC LIMIT $top_k
"""
    + _CHUNK_RETURN
)

CHUNKS_BY_IDS = """
MATCH (node:Chunk {tenant_id: $tenant_id}) WHERE node.id IN $chunk_ids AND NOT node.document_id IN $denied
WITH node, 1.0 AS score
""" + _CHUNK_RETURN

CHUNKS_MENTIONING = """
MATCH (node:Chunk {tenant_id: $tenant_id})-[:MENTIONS]->(e:Entity {tenant_id: $tenant_id})
WHERE e.id IN $entity_ids AND NOT node.document_id IN $denied
WITH node, count(DISTINCT e) AS hits
WITH node, toFloat(hits) / $n_entities AS score
ORDER BY score DESC, node.chunk_index ASC LIMIT $top_k
""" + _CHUNK_RETURN

LINK_ENTITIES_EXACT = f"""
UNWIND $names AS q
MATCH (e:Entity {{tenant_id: $tenant_id}})
WHERE {ENTITY_VISIBLE} AND (e.normalized_name = q.key OR toLower(e.name) = q.lower
      OR (q.lower IN [a IN coalesce(e.aliases, []) | toLower(a)] AND {_clean("e")}))
RETURN q.raw AS query, {_entity_columns()}, 1.0 AS score
"""

LINK_ENTITIES_FUZZY = f"""
UNWIND $names AS q
MATCH (e:Entity {{tenant_id: $tenant_id}})
WHERE {ENTITY_VISIBLE} AND any(tok IN q.tokens WHERE e.normalized_name CONTAINS tok)
WITH q, e, size([tok IN q.tokens WHERE e.normalized_name CONTAINS tok]) AS hit
RETURN q.raw AS query, {_entity_columns()}, toFloat(hit) / size(q.tokens) AS score
ORDER BY score DESC LIMIT $limit
"""

ENTITIES_IN_TEXT = f"""
MATCH (e:Entity {{tenant_id: $tenant_id}})
WHERE {ENTITY_VISIBLE} AND size(e.normalized_name) > 1 AND (
      (' ' + $text + ' ') CONTAINS (' ' + e.normalized_name + ' ')
   OR ({_clean("e")} AND any(a IN coalesce(e.aliases, []) WHERE size(a) > 2
                                 AND (' ' + $text + ' ') CONTAINS (' ' + toLower(a) + ' '))))
RETURN {_entity_columns()}, 1.0 AS score
LIMIT 25
"""

# 1-hop facts around linked entities (both directions), optional relationship filter.
NEIGHBORHOOD = f"""
MATCH (s:Entity {{tenant_id: $tenant_id}})-[r]->(t:Entity {{tenant_id: $tenant_id}})
WHERE (s.id IN $entity_ids OR t.id IN $entity_ids)
  AND ($rel_types IS NULL OR type(r) IN $rel_types) AND {REL_VISIBLE}
RETURN {_rel_columns()}, 1 AS hops
LIMIT $limit
"""

# Entities connected to *all* anchor entities (e.g. a project managed by Rahul that uses Kafka).
COMMON_NEIGHBORS = f"""
UNWIND $anchors AS anchor
MATCH (a:Entity {{id: anchor.id, tenant_id: $tenant_id}})-[r]-(m:Entity {{tenant_id: $tenant_id}})
WHERE NOT m.id IN $entity_ids AND (anchor.rels IS NULL OR type(r) IN anchor.rels) AND {REL_VISIBLE}
WITH m, count(DISTINCT a) AS anchors
WHERE anchors >= $min_anchors
RETURN m.id AS id, m.name AS name, m.type AS type, anchors
ORDER BY anchors DESC LIMIT $limit
"""

# Multi-hop paths between anchor pairs, bounded length, tenant-checked on every node.
PATHS_BETWEEN = f"""
MATCH (a:Entity {{tenant_id: $tenant_id}}), (b:Entity {{tenant_id: $tenant_id}})
WHERE a.id IN $entity_ids AND b.id IN $entity_ids AND a.id < b.id
MATCH p = allShortestPaths((a)-[*..{{max_hops}}]-(b))
WHERE all(n IN nodes(p) WHERE n.tenant_id = $tenant_id AND n:Entity)
  AND all(x IN relationships(p) WHERE {_visible("x")})
WITH p LIMIT $limit
UNWIND relationships(p) AS r
WITH DISTINCT r, length(p) AS hops
WITH startNode(r) AS s, r, endNode(r) AS t, hops
RETURN {_rel_columns()}, hops
"""

# Shortest connections between two entities, each one kept in order from the first entity to the second.
_FACT_TYPES = "|".join(r.value for r in RelationType)  # never through chunks or documents
CONNECTIONS = f"""
MATCH (a:Entity {{id: $source_id, tenant_id: $tenant_id}}), (b:Entity {{id: $target_id, tenant_id: $tenant_id}})
MATCH p = allShortestPaths((a)-[:{_FACT_TYPES}*..{{max_hops}}]-(b))
WHERE all(n IN nodes(p) WHERE n.tenant_id = $tenant_id AND n:Entity)
  AND all(x IN relationships(p) WHERE {_visible("x")})
WITH p LIMIT $limit
RETURN [n IN nodes(p) | {{id: n.id, name: n.name, type: n.type}}] AS nodes,
       [r IN relationships(p) | {_rel_map("r")}] AS steps
"""

# What the visible graph can be asked about: for every relationship type and direction, the entities with the most
# links of that kind (ties: the best connected entity first).
QUESTION_TOPICS = f"""
MATCH (s:Entity {{tenant_id: $tenant_id}})-[r]->(t:Entity {{tenant_id: $tenant_id}})
WHERE type(r) IN $rel_types AND {REL_VISIBLE}
UNWIND [{{anchor: s, side: 'source', other: t}}, {{anchor: t, side: 'target', other: s}}] AS x
WITH x.anchor AS anchor, collect({{relationship: type(r), side: x.side, other: x.other}}) AS facts
UNWIND facts AS f
WITH anchor, size(facts) AS degree, f.relationship AS relationship, f.side AS side, f.other AS other
WITH anchor, degree, relationship, side, other.type AS other_type, count(DISTINCT other) AS links
ORDER BY links DESC, degree DESC, anchor.name ASC
WITH relationship, side, anchor.type AS type, other_type, collect({{name: anchor.name, links: links}}) AS names
RETURN relationship, side, type, other_type, names[..$per_kind] AS names
"""

# "Which people work on projects that use X?" - the technologies with the most people two steps away.
TWO_STEP_TOPICS = f"""
MATCH (p:Entity {{tenant_id: $tenant_id, type: 'Person'}})-[r1:WORKS_ON]->(j:Entity {{tenant_id: $tenant_id, type: 'Project'}})
      -[r2:USES]->(t:Entity {{tenant_id: $tenant_id, type: 'Technology'}})
WHERE {_visible("r1")} AND {_visible("r2")}
WITH t.name AS name, count(DISTINCT p) AS links
RETURN name, links ORDER BY links DESC, name ASC LIMIT $per_kind
"""

# Entities that a visible passage explains ("Kafka is a ..."), the best connected ones first. The passages decide, not the
# stored description: that one is withheld as soon as a single hidden document mentions the entity.
DEFINED_ENTITIES = f"""
MATCH (e:Entity {{tenant_id: $tenant_id}})
WHERE e.type IN $types AND {ENTITY_VISIBLE}
OPTIONAL MATCH (e)-[r]-(:Entity {{tenant_id: $tenant_id}}) WHERE {REL_VISIBLE}
WITH e, count(r) AS degree
ORDER BY degree DESC, e.name ASC LIMIT 100
WHERE EXISTS {{
  MATCH (c:Chunk {{tenant_id: $tenant_id}})-[:MENTIONS]->(e)
  WHERE NOT c.document_id IN $denied AND any(verb IN [' is a ', ' is an ', ' is the '] WHERE c.text CONTAINS e.name + verb)
}}
RETURN e.name AS name, e.type AS type LIMIT $limit
"""

# ------------------------------------------------------------ graph explorer
GRAPH_STATS = f"""
CALL () {{ MATCH (e:Entity {{tenant_id: $tenant_id}}) WHERE {ENTITY_VISIBLE} RETURN count(e) AS entities }}
CALL () {{ MATCH (:Entity {{tenant_id: $tenant_id}})-[r]->(:Entity {{tenant_id: $tenant_id}}) WHERE {REL_VISIBLE}
          RETURN count(r) AS relationships }}
CALL () {{ MATCH (c:Chunk {{tenant_id: $tenant_id}}) WHERE NOT c.document_id IN $denied RETURN count(c) AS chunks }}
CALL () {{ MATCH (d:Document {{tenant_id: $tenant_id}}) WHERE NOT d.id IN $denied RETURN count(d) AS documents }}
RETURN entities, relationships, chunks, documents
"""

ENTITIES_BY_TYPE = f"""
MATCH (e:Entity {{tenant_id: $tenant_id}}) WHERE {ENTITY_VISIBLE} RETURN e.type AS type, count(*) AS n
"""

RELATIONSHIPS_BY_TYPE = f"""
MATCH (:Entity {{tenant_id: $tenant_id}})-[r]->(:Entity {{tenant_id: $tenant_id}}) WHERE {REL_VISIBLE}
RETURN type(r) AS type, count(*) AS n
"""

_ENTITY_DETAIL = f"""
OPTIONAL MATCH (e)-[r]-(:Entity {{tenant_id: $tenant_id}}) WHERE {REL_VISIBLE}
WITH e, count(r) AS degree
RETURN {_entity_columns()},
       CASE WHEN {_clean("e")} THEN coalesce(e.aliases, []) ELSE [] END AS aliases, degree,
       [d IN coalesce(e.document_ids, []) WHERE NOT d IN $denied] AS document_ids
"""

SEARCH_ENTITIES = f"""
MATCH (e:Entity {{tenant_id: $tenant_id}})
WHERE {ENTITY_VISIBLE}
  AND ($q IS NULL OR toLower(e.name) CONTAINS toLower($q) OR e.normalized_name CONTAINS toLower($q))
  AND ($types IS NULL OR e.type IN $types)
{_ENTITY_DETAIL}
ORDER BY degree DESC, name ASC SKIP $offset LIMIT $limit
"""

ENTITY_BY_ID = f"""
MATCH (e:Entity {{id: $entity_id, tenant_id: $tenant_id}}) WHERE {ENTITY_VISIBLE}
{_ENTITY_DETAIL}
"""

# One indexed passage of a document plus the ids of its neighbours. Without a chunk id: the first passage.
PASSAGE = """
MATCH (c:Chunk {tenant_id: $tenant_id, document_id: $document_id})
WHERE NOT c.document_id IN $denied AND ($chunk_id IS NULL OR c.id = $chunk_id)
WITH c ORDER BY c.chunk_index ASC LIMIT 1
OPTIONAL MATCH (before:Chunk {tenant_id: $tenant_id, document_id: $document_id, chunk_index: c.chunk_index - 1})
OPTIONAL MATCH (after:Chunk {tenant_id: $tenant_id, document_id: $document_id, chunk_index: c.chunk_index + 1})
RETURN c.id AS chunk_id, c.document_id AS document_id, c.source_filename AS source_filename,
       c.page_number AS page_number, c.section AS section, c.text AS text,
       coalesce(c.content_type, 'text') AS content_type, before.id AS previous_id, after.id AS next_id
"""

ENTITY_SOURCES = """
MATCH (c:Chunk {tenant_id: $tenant_id})-[:MENTIONS]->(e:Entity {id: $entity_id, tenant_id: $tenant_id})
WHERE NOT c.document_id IN $denied
RETURN c.id AS chunk_id, c.document_id AS document_id, c.source_filename AS source_filename,
       c.page_number AS page_number, c.section AS section, left(c.text, 300) AS snippet
ORDER BY c.source_filename, c.chunk_index LIMIT $limit
"""

SUBGRAPH = f"""
MATCH (s:Entity {{tenant_id: $tenant_id}})-[r]->(t:Entity {{tenant_id: $tenant_id}})
WHERE ($entity_id IS NULL OR s.id = $entity_id OR t.id = $entity_id)
  AND ($types IS NULL OR (s.type IN $types AND t.type IN $types)) AND {REL_VISIBLE}
RETURN {_rel_columns()}
LIMIT $limit
"""

EXPAND_SUBGRAPH = f"""
MATCH (center:Entity {{id: $entity_id, tenant_id: $tenant_id}})
MATCH p = (center)-[*1..{{depth}}]-(n:Entity {{tenant_id: $tenant_id}})
WHERE all(x IN nodes(p) WHERE x:Entity AND x.tenant_id = $tenant_id)
  AND all(x IN relationships(p) WHERE {_visible("x")})
WITH p LIMIT $limit
UNWIND relationships(p) AS r
WITH DISTINCT r
WITH startNode(r) AS s, r, endNode(r) AS t
RETURN {_rel_columns()}
"""
