"""Domain models for the Knowledge Graph integration."""

from enum import Enum

from pydantic import BaseModel


class GraphMode(str, Enum):
    """Enrichment strategy used by GraphEnricher."""

    PARALLEL_HYBRID = "PARALLEL_HYBRID"
    CHUNK_ENRICHMENT = "CHUNK_ENRICHMENT"
    QUERY_FALLBACK = "QUERY_FALLBACK"
    QUERY_ENRICHMENT = "QUERY_ENRICHMENT"


class GraphRelation(BaseModel, frozen=True):
    """A single relation retrieved from Neo4j."""

    from_entity: str
    relation_type: str
    to_entity: str
    trust_score: float | None = None
    evidence_text: str | None = None
    description: str | None = None


class GraphEnricherOutput(BaseModel, frozen=True):
    """Result produced by the GraphEnricher."""

    query_graph_context: str | None = None
    chunk_graph_contexts: dict[str, str] = {}
    mode_used: GraphMode = GraphMode.QUERY_ENRICHMENT
    entities_found: int = 0
    relations_found: int = 0
    latency_ms: float = 0.0
