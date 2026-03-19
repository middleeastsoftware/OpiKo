# OpiKo Architecture Overview

## Tri-Store Design

OpiKo uses three storage backends, each optimized for a specific purpose:

### PostgreSQL (Source of Truth)

- Stores documents, chunks, jobs, and errors
- Provides transactional consistency and referential integrity
- Tracks document lifecycle status and embedding progress

### MongoDB (Flexible Metadata)

- Stores document metadata and chunk enrichments
- Schema-free design allows arbitrary custom fields
- Enrichments include summaries, entities, and keywords

### Qdrant (Vector Search)

- Stores chunk embeddings for semantic similarity search
- One collection per embedding model
- Supports filtering by document attributes

## Ingest Pipeline

The ingestion pipeline processes documents through these stages:

1. **Discovery** - Find files matching source patterns
2. **Loading** - Read and parse document content
3. **Chunking** - Split into semantically meaningful pieces
4. **Storage** - Persist to PostgreSQL and MongoDB
5. **Embedding** - Generate vector embeddings (background)
6. **Enrichment** - Extract summaries, entities, keywords (background)

## Search Flow

```
Query -> Embed -> Vector Search -> Filter -> Hydrate -> Return
```

The search engine embeds the query, performs approximate nearest neighbor search in Qdrant, applies metadata filters, and hydrates results with enrichment data from MongoDB.
