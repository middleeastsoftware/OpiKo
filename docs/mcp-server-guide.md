# OpiKo MCP Server Guide

The OpiKo MCP (Model Context Protocol) server exposes all RAG capabilities to AI agents like Claude Desktop. It runs as a separate process sharing the same tri-store backend (PostgreSQL + MongoDB + Qdrant).

## Quick Start

```bash
# Start with stdio transport (default, for Claude Desktop)
uv run opiko mcp-serve

# Start with SSE transport (for HTTP-based clients)
uv run opiko mcp-serve --transport sse --host 0.0.0.0 --port 8001
```

## Claude Desktop Configuration

Add the following to your Claude Desktop configuration file:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "opiko": {
      "command": "uv",
      "args": ["run", "opiko", "mcp-serve"],
      "cwd": "/path/to/OpiKo"
    }
  }
}
```

After saving, restart Claude Desktop. OpiKo tools will appear in the tools menu.

## Available Tools

### Search

| Tool | Description | Parameters |
|------|-------------|------------|
| `search` | Semantic search with filters | `query` (required), `top_k` (default: 5), `collection`, `score_threshold` |
| `search_history` | List recent search logs | `limit` (default: 10) |

### Ingest

| Tool | Description | Parameters |
|------|-------------|------------|
| `ingest` | Ingest documents from path/URL | `source` (required), `collection` (default: "default") |
| `ingest_status` | Check ingest job status | `job_id` (required) |
| `embed` | Run pending embeddings | (none) |
| `enrich` | Run chunk enrichments | `force` (default: false) |

### Documents

| Tool | Description | Parameters |
|------|-------------|------------|
| `list_documents` | List ingested documents | `collection`, `limit` (default: 20), `offset` (default: 0) |
| `get_document` | Document details with chunks | `document_id` (required) |
| `list_collections` | Collections with doc counts | (none) |

### Evaluate

| Tool | Description | Parameters |
|------|-------------|------------|
| `evaluate` | Run RAGAS evaluation | `query`, `answer`, `context_chunks` (all required), `ground_truth` |

### System

| Tool | Description | Parameters |
|------|-------------|------------|
| `health` | Check all store backends | (none) |
| `store_credential` | Store encrypted API key | `provider`, `name`, `value` (all required) |
| `get_settings` | View settings (secrets masked) | (none) |
| `update_setting` | Change runtime setting | `key`, `value` (both required) |

## Available Resources

| URI | Description |
|-----|-------------|
| `opiko://health` | System health status (JSON) |
| `opiko://collections` | All collections with document counts (JSON) |

## Example Workflows

### 1. Ingest, Embed, and Search

```
User: "Ingest the documents in /data/reports/ and make them searchable"

Claude will:
1. Call `ingest(source="/data/reports/", collection="reports")`
2. Call `embed()` to generate vector embeddings
3. Call `search(query="quarterly revenue trends", collection="reports")`
```

### 2. Search and Evaluate Answer Quality

```
User: "Search for information about security policies and evaluate your answer"

Claude will:
1. Call `search(query="security policies")`
2. Generate an answer from the results
3. Call `evaluate(query="...", answer="...", context_chunks=[...])`
```

### 3. System Health and Collection Overview

```
User: "What's the status of the knowledge base?"

Claude will:
1. Call `health()` to check all backends
2. Call `list_collections()` to show available collections
3. Call `list_documents(limit=5)` for recent documents
```

## Environment Variables

The MCP server uses the same environment variables as the main OpiKo application. Key variables:

- `OPIKO_PG_HOST`, `OPIKO_PG_PORT`, etc. -- PostgreSQL connection
- `OPIKO_MONGO_HOST`, `OPIKO_MONGO_PORT`, etc. -- MongoDB connection
- `OPIKO_QDRANT_HOST`, `OPIKO_QDRANT_PORT` -- Qdrant connection
- `OPIKO_OPENAI_API_KEY` -- OpenAI API key for embeddings
- `OPIKO_CREDENTIAL_ENCRYPTION_KEY` -- Fernet key for credential storage

## Troubleshooting

### "Connection refused" errors
Ensure all three storage backends are running:
```bash
make docker-up
uv run opiko health
```

### Embedding failures
Store your API key before running embeddings:
```
Use the store_credential tool with provider="openai", name="default", value="sk-..."
```

### MCP server not appearing in Claude Desktop
1. Verify the `cwd` path in claude_desktop_config.json is correct
2. Ensure `uv` is in your PATH
3. Restart Claude Desktop after config changes
