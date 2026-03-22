#!/usr/bin/env bash
# OpiKo RAG Enhancements — Integration Tests
#
# Prerequisites:
#   make docker-up && make migrate && make serve
#
# Usage:
#   chmod +x docs/integration-tests.sh
#   ./docs/integration-tests.sh
#
# To test specific features, set env vars before starting the server:
#   OPIKO_PRE_RETRIEVE_ENABLED=true
#   OPIKO_PRE_RETRIEVE_STRATEGY=rewrite|hyde|multi_query
#   OPIKO_ROUTE_ENABLED=true
#   OPIKO_RETRIEVE_HYBRID_ENABLED=true
#   OPIKO_CHUNKING_PARENT_CHILD_ENABLED=true
#   OPIKO_CHUNKING_CONTEXTUAL_ENABLED=true
#   OPIKO_REFINE_MERGE_ENABLED=true
#   OPIKO_REFINE_ENTITY_BOOST_ENABLED=true
#   OPIKO_REFINE_RERANK_STAGES='[{"provider":"cross_encoder","top_n":10},{"provider":"cohere","top_n":3}]'
#   OPIKO_REFINE_COMPRESS_ENABLED=true

set -euo pipefail
BASE="${OPIKO_BASE_URL:-http://localhost:8000}"

pass=0
fail=0

check() {
    local name="$1"
    local status="$2"
    if [ "$status" -eq 0 ]; then
        echo "  PASS: $name"
        ((pass++))
    else
        echo "  FAIL: $name"
        ((fail++))
    fi
}

echo "=== OpiKo RAG Enhancement Integration Tests ==="
echo "Server: $BASE"
echo ""

# 1. Health
echo "--- 1. Health Check ---"
response=$(curl -sf "$BASE/health" 2>/dev/null) && check "Health endpoint returns 200" 0 || check "Health endpoint returns 200" 1
echo "$response" | python3 -m json.tool 2>/dev/null || true
echo ""

# 2. Ingest a document
echo "--- 2. Ingest Test Document ---"
response=$(curl -sf -X POST "$BASE/ingest/run" \
  -H "Content-Type: application/json" \
  -d '{"source": "docs/plans/2026-03-21-production-gap-analysis.md", "collection": "integration_test"}' 2>/dev/null) \
  && check "Ingest document" 0 || check "Ingest document" 1
echo "$response" | python3 -m json.tool 2>/dev/null || true
echo ""

# 3. Trigger embedding
echo "--- 3. Run Embedding ---"
sleep 2
response=$(curl -sf -X POST "$BASE/ingest/embed" 2>/dev/null) \
  && check "Embedding job" 0 || check "Embedding job" 1
echo ""

# 4. Basic vector search
echo "--- 4. Basic Vector Search ---"
response=$(curl -sf -X POST "$BASE/retrieve/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "What are the security gaps in OpiKo?", "top_k": 3, "collection": "integration_test"}' 2>/dev/null) \
  && check "Vector search" 0 || check "Vector search" 1
echo "$response" | python3 -m json.tool 2>/dev/null | head -30 || true
echo ""

# 5. Search with query rewriting (pre-retrieve)
echo "--- 5. Pre-Retrieve: Query Rewriting ---"
echo "  (Requires: OPIKO_PRE_RETRIEVE_ENABLED=true OPIKO_PRE_RETRIEVE_STRATEGY=rewrite)"
response=$(curl -sf -X POST "$BASE/retrieve/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "whats missing for prod", "top_k": 3, "collection": "integration_test"}' 2>/dev/null) \
  && check "Search with pre-retrieve" 0 || check "Search with pre-retrieve" 1
echo ""

# 6. Search with HyDE
echo "--- 6. Pre-Retrieve: HyDE ---"
echo "  (Requires: OPIKO_PRE_RETRIEVE_STRATEGY=hyde)"
response=$(curl -sf -X POST "$BASE/retrieve/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "How does the evaluation system work?", "top_k": 3}' 2>/dev/null) \
  && check "Search with HyDE" 0 || check "Search with HyDE" 1
echo ""

# 7. Search with multi-query
echo "--- 7. Pre-Retrieve: Multi-Query Expansion ---"
echo "  (Requires: OPIKO_PRE_RETRIEVE_STRATEGY=multi_query)"
response=$(curl -sf -X POST "$BASE/retrieve/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "authentication and rate limiting", "top_k": 5}' 2>/dev/null) \
  && check "Search with multi-query" 0 || check "Search with multi-query" 1
echo ""

# 8. Hybrid search (dense + keyword)
echo "--- 8. Hybrid Search ---"
echo "  (Requires: OPIKO_RETRIEVE_HYBRID_ENABLED=true)"
response=$(curl -sf -X POST "$BASE/retrieve/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "OPIKO_PG_HOST configuration", "top_k": 3}' 2>/dev/null) \
  && check "Hybrid search" 0 || check "Hybrid search" 1
echo ""

# 9. Query routing
echo "--- 9. Query Routing ---"
echo "  (Requires: OPIKO_ROUTE_ENABLED=true)"
response=$(curl -sf -X POST "$BASE/retrieve/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "What is MCP?", "top_k": 3}' 2>/dev/null) \
  && check "Search with routing" 0 || check "Search with routing" 1
echo ""

# 10. Parent-child chunking
echo "--- 10. Parent-Child Chunking ---"
echo "  (Requires: OPIKO_CHUNKING_PARENT_CHILD_ENABLED=true)"
response=$(curl -sf -X POST "$BASE/ingest/run" \
  -H "Content-Type: application/json" \
  -d '{"source": "docs/plans/2026-03-22-rag-enhancements-addendum.md", "collection": "parent_child_test"}' 2>/dev/null) \
  && check "Ingest with parent-child" 0 || check "Ingest with parent-child" 1
echo ""

# 11. Contextual chunking
echo "--- 11. Contextual Chunking ---"
echo "  (Requires: OPIKO_CHUNKING_CONTEXTUAL_ENABLED=true)"
response=$(curl -sf -X POST "$BASE/ingest/run" \
  -H "Content-Type: application/json" \
  -d '{"source": "docs/plans/2026-03-22-rag-enhancements-addendum.md", "collection": "contextual_test"}' 2>/dev/null) \
  && check "Ingest with contextual chunking" 0 || check "Ingest with contextual chunking" 1
echo ""

# 12. Search history
echo "--- 12. Search History ---"
response=$(curl -sf "$BASE/retrieve/history?limit=3" 2>/dev/null) \
  && check "Search history" 0 || check "Search history" 1
echo ""

# 13. Settings (verify new configs visible)
echo "--- 13. Settings Endpoint ---"
response=$(curl -sf "$BASE/settings" 2>/dev/null) \
  && check "Settings endpoint" 0 || check "Settings endpoint" 1
echo ""

# Summary
echo "=== Results ==="
echo "Passed: $pass"
echo "Failed: $fail"
echo "Total:  $((pass + fail))"
[ "$fail" -eq 0 ] && echo "ALL TESTS PASSED" || echo "SOME TESTS FAILED"
exit $fail
