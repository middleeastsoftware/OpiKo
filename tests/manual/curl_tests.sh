#!/usr/bin/env bash
# ============================================================================
# OpiKo Manual Test Suite — 108 cases
# ============================================================================
# Prerequisites: docker compose up, uv run opiko serve, jq installed
#
# Usage: bash tests/manual/curl_tests.sh [BASE_URL]
#   BASE_URL defaults to http://localhost:8000
# ============================================================================

set -euo pipefail

BASE_URL="${1:-http://localhost:8000}"
PASS=0
FAIL=0
SKIP=0
TOTAL=0
RANDOM_UUID="00000000-0000-0000-0000-000000000000"

# Runtime variables populated during tests
JOB_ID=""
DOC_ID=""
QUERY_ID=""

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

# ---- Helper Functions -------------------------------------------------------

log_test() {
    local num="$1"
    local desc="$2"
    TOTAL=$((TOTAL + 1))
    printf "\n${CYAN}# Test %3d${NC} — %s\n" "$num" "$desc"
}

pass() {
    PASS=$((PASS + 1))
    printf "  ${GREEN}PASS${NC} %s\n" "$1"
}

fail() {
    FAIL=$((FAIL + 1))
    printf "  ${RED}FAIL${NC} %s\n" "$1"
}

skip() {
    SKIP=$((SKIP + 1))
    printf "  ${YELLOW}SKIP${NC} %s\n" "$1"
}

# assert_status <actual_status> <expected_status> [label]
assert_status() {
    local actual="$1"
    local expected="$2"
    local label="${3:-HTTP status}"
    if [ "$actual" = "$expected" ]; then
        pass "$label: $actual == $expected"
    else
        fail "$label: got $actual, expected $expected"
    fi
}

# assert_json <json_string> <jq_expression> <expected_value> [label]
assert_json() {
    local json="$1"
    local expr="$2"
    local expected="$3"
    local label="${4:-JSON check}"
    local actual
    actual=$(echo "$json" | jq -r "$expr" 2>/dev/null || echo "__JQ_ERROR__")
    if [ "$actual" = "$expected" ]; then
        pass "$label: $expr == $expected"
    else
        fail "$label: $expr got '$actual', expected '$expected'"
    fi
}

# assert_json_exists <json_string> <jq_expression> [label]
assert_json_exists() {
    local json="$1"
    local expr="$2"
    local label="${3:-Field exists}"
    local result
    result=$(echo "$json" | jq -e "$expr" 2>/dev/null && echo "yes" || echo "no")
    if [ "$result" = "yes" ]; then
        pass "$label: $expr exists"
    else
        fail "$label: $expr missing"
    fi
}

# assert_json_type <json_string> <jq_expression> <type: array|object|string|number|boolean> [label]
assert_json_type() {
    local json="$1"
    local expr="$2"
    local expected_type="$3"
    local label="${4:-Type check}"
    local actual_type
    actual_type=$(echo "$json" | jq -r "$expr | type" 2>/dev/null || echo "__ERROR__")
    if [ "$actual_type" = "$expected_type" ]; then
        pass "$label: $expr is $expected_type"
    else
        fail "$label: $expr is '$actual_type', expected '$expected_type'"
    fi
}

# assert_json_gt <json_string> <jq_expression> <threshold> [label]
assert_json_gt() {
    local json="$1"
    local expr="$2"
    local threshold="$3"
    local label="${4:-Greater than}"
    local val
    val=$(echo "$json" | jq -r "$expr" 2>/dev/null || echo "0")
    if echo "$val $threshold" | awk '{exit !($1 > $2)}'; then
        pass "$label: $expr ($val) > $threshold"
    else
        fail "$label: $expr ($val) not > $threshold"
    fi
}

# assert_json_length_lte <json_string> <jq_expression> <max> [label]
assert_json_length_lte() {
    local json="$1"
    local expr="$2"
    local max="$3"
    local label="${4:-Length check}"
    local len
    len=$(echo "$json" | jq -r "$expr | length" 2>/dev/null || echo "0")
    if [ "$len" -le "$max" ]; then
        pass "$label: length $len <= $max"
    else
        fail "$label: length $len > $max"
    fi
}

# assert_contains_text <body_string> <substring> [label]
assert_contains_text() {
    local body="$1"
    local substring="$2"
    local label="${3:-Contains text}"
    if echo "$body" | grep -q "$substring"; then
        pass "$label: contains '$substring'"
    else
        fail "$label: missing '$substring'"
    fi
}

# do_request <method> <path> [body] → sets RESP_STATUS and RESP_BODY
RESP_STATUS=""
RESP_BODY=""
do_request() {
    local method="$1"
    local path="$2"
    local body="${3:-}"
    local url="${BASE_URL}${path}"
    local tmp
    tmp=$(mktemp)

    if [ -n "$body" ]; then
        RESP_STATUS=$(curl -s -o "$tmp" -w '%{http_code}' \
            -X "$method" "$url" \
            -H "Content-Type: application/json" \
            -d "$body" 2>/dev/null)
    else
        RESP_STATUS=$(curl -s -o "$tmp" -w '%{http_code}' \
            -X "$method" "$url" 2>/dev/null)
    fi

    RESP_BODY=$(cat "$tmp")
    rm -f "$tmp"
}

# do_request_no_body <method> <path> → POST with no body at all
do_request_no_body() {
    local method="$1"
    local path="$2"
    local url="${BASE_URL}${path}"
    local tmp
    tmp=$(mktemp)

    RESP_STATUS=$(curl -s -o "$tmp" -w '%{http_code}' \
        -X "$method" "$url" \
        -H "Content-Type: application/json" 2>/dev/null)

    RESP_BODY=$(cat "$tmp")
    rm -f "$tmp"
}

# do_request_raw <method> <path> <raw_data> → send raw non-JSON
do_request_raw() {
    local method="$1"
    local path="$2"
    local data="$3"
    local url="${BASE_URL}${path}"
    local tmp
    tmp=$(mktemp)

    RESP_STATUS=$(curl -s -o "$tmp" -w '%{http_code}' \
        -X "$method" "$url" \
        -H "Content-Type: application/json" \
        --data-raw "$data" 2>/dev/null)

    RESP_BODY=$(cat "$tmp")
    rm -f "$tmp"
}

# ============================================================================
printf "${BOLD}OpiKo Manual Test Suite${NC}\n"
printf "Target: %s\n" "$BASE_URL"
printf "Started: %s\n" "$(date)"
printf "============================================================\n"

# ============================================================================
# Section A: OpenAPI & Docs (Tests 1-4)
# ============================================================================
printf "\n${BOLD}=== Section A: OpenAPI & Docs ===${NC}\n"

log_test 1 "Swagger UI loads"
do_request GET "/docs"
assert_status "$RESP_STATUS" "200"
assert_contains_text "$RESP_BODY" "swagger" "HTML contains swagger"

log_test 2 "ReDoc loads"
do_request GET "/redoc"
assert_status "$RESP_STATUS" "200"
assert_contains_text "$RESP_BODY" "redoc" "HTML contains redoc"

log_test 3 "OpenAPI JSON valid"
do_request GET "/openapi.json"
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".paths" "Has paths"
assert_json_exists "$RESP_BODY" ".components" "Has components"

log_test 4 "Tag metadata present"
do_request GET "/openapi.json"
assert_status "$RESP_STATUS" "200"
TAG_COUNT=$(echo "$RESP_BODY" | jq '.tags | length' 2>/dev/null || echo "0")
if [ "$TAG_COUNT" -eq 3 ]; then
    pass "Has 3 tags"
else
    fail "Expected 3 tags, got $TAG_COUNT"
fi

# ============================================================================
# Section B: Health (Tests 5-9)
# ============================================================================
printf "\n${BOLD}=== Section B: Health ===${NC}\n"

log_test 5 "All stores healthy"
do_request GET "/health"
assert_status "$RESP_STATUS" "200"
assert_json "$RESP_BODY" ".overall_healthy" "true" "Overall healthy"
STORE_COUNT=$(echo "$RESP_BODY" | jq '.stores | length' 2>/dev/null || echo "0")
if [ "$STORE_COUNT" -eq 3 ]; then
    pass "Has 3 stores"
else
    fail "Expected 3 stores, got $STORE_COUNT"
fi

log_test 6 "Response structure"
do_request GET "/health"
assert_status "$RESP_STATUS" "200"
for i in 0 1 2; do
    assert_json_exists "$RESP_BODY" ".stores[$i].name" "Store $i has name"
    assert_json_exists "$RESP_BODY" ".stores[$i].healthy" "Store $i has healthy"
    assert_json_exists "$RESP_BODY" ".stores[$i].latency_ms" "Store $i has latency_ms"
done

log_test 7 "Latency is positive"
do_request GET "/health"
assert_status "$RESP_STATUS" "200"
for i in 0 1 2; do
    assert_json_gt "$RESP_BODY" ".stores[$i].latency_ms" "0" "Store $i latency"
done

log_test 8 "Store names correct"
do_request GET "/health"
assert_status "$RESP_STATUS" "200"
STORE_NAMES=$(echo "$RESP_BODY" | jq -r '[.stores[].name] | sort | join(",")' 2>/dev/null)
if [ "$STORE_NAMES" = "mongodb,postgresql,qdrant" ]; then
    pass "Store names: $STORE_NAMES"
else
    fail "Store names: got '$STORE_NAMES', expected 'mongodb,postgresql,qdrant'"
fi

log_test 9 "Unhealthy store (stop qdrant first)"
skip "Manual test — run: docker compose stop qdrant, then curl $BASE_URL/health, expect 503"

# ============================================================================
# Section C: Ingest Run (Tests 10-21)
# ============================================================================
printf "\n${BOLD}=== Section C: Ingest Run ===${NC}\n"

log_test 10 "Ingest local txt file"
do_request POST "/ingest/run" '{"source": "tests/manual/test_data/sample.txt"}'
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".job" "Has job"
assert_json_exists "$RESP_BODY" ".job.id" "Job has id"
JOB_ID=$(echo "$RESP_BODY" | jq -r '.job.id' 2>/dev/null || echo "")
printf "  ${CYAN}INFO${NC} Stored job_id=%s\n" "$JOB_ID"

log_test 11 "Ingest local md file"
do_request POST "/ingest/run" '{"source": "tests/manual/test_data/sample.md"}'
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".job" "Has job"

log_test 12 "Ingest with profile"
do_request POST "/ingest/run" '{"source": "tests/manual/test_data/sample.txt", "profile": "test"}'
assert_status "$RESP_STATUS" "200"

log_test 13 "Non-existent source"
do_request POST "/ingest/run" '{"source": "/nonexistent/path"}'
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".job" "Has job (with errors)"

log_test 14 "Empty source string"
do_request POST "/ingest/run" '{"source": ""}'
assert_status "$RESP_STATUS" "200"

log_test 15 "Missing source field"
do_request POST "/ingest/run" '{}'
assert_status "$RESP_STATUS" "422"

log_test 16 "Invalid JSON body"
do_request_raw POST "/ingest/run" "not json"
assert_status "$RESP_STATUS" "422"

log_test 17 "Extra fields ignored"
do_request POST "/ingest/run" '{"source": "tests/manual/test_data/sample.txt", "foo": "bar"}'
assert_status "$RESP_STATUS" "200"

log_test 18 "Source with spaces in path"
do_request POST "/ingest/run" '{"source": "tests/manual/test data/"}'
assert_status "$RESP_STATUS" "200"

log_test 19 "No body at all"
do_request_no_body POST "/ingest/run"
assert_status "$RESP_STATUS" "422"

log_test 20 "Non-existent profile"
do_request POST "/ingest/run" '{"source": "tests/manual/test_data/sample.txt", "profile": "nonexistent_xyz"}'
assert_status "$RESP_STATUS" "200"

log_test 21 "Directory source"
do_request POST "/ingest/run" '{"source": "tests/manual/test_data/"}'
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".job" "Has job"

# ============================================================================
# Section D: Ingest Jobs (Tests 22-33)
# ============================================================================
printf "\n${BOLD}=== Section D: Ingest Jobs ===${NC}\n"

log_test 22 "List jobs default"
do_request GET "/ingest/jobs"
assert_status "$RESP_STATUS" "200"
assert_json_type "$RESP_BODY" "." "array" "Response is array"

log_test 23 "List jobs limit=5"
do_request GET "/ingest/jobs?limit=5"
assert_status "$RESP_STATUS" "200"
assert_json_length_lte "$RESP_BODY" "." "5" "Max 5 items"

log_test 24 "List jobs offset=1"
do_request GET "/ingest/jobs?offset=1"
assert_status "$RESP_STATUS" "200"
assert_json_type "$RESP_BODY" "." "array" "Response is array"

log_test 25 "List jobs limit=1 offset=0"
do_request GET "/ingest/jobs?limit=1&offset=0"
assert_status "$RESP_STATUS" "200"
JOB_COUNT=$(echo "$RESP_BODY" | jq 'length' 2>/dev/null || echo "0")
if [ "$JOB_COUNT" -le 1 ]; then
    pass "At most 1 item"
else
    fail "Expected at most 1, got $JOB_COUNT"
fi

log_test 26 "List jobs limit=0 (invalid)"
do_request GET "/ingest/jobs?limit=0"
assert_status "$RESP_STATUS" "422"

log_test 27 "List jobs limit=101 (invalid)"
do_request GET "/ingest/jobs?limit=101"
assert_status "$RESP_STATUS" "422"

log_test 28 "List jobs offset=-1 (invalid)"
do_request GET "/ingest/jobs?offset=-1"
assert_status "$RESP_STATUS" "422"

log_test 29 "List jobs limit=100 (boundary)"
do_request GET "/ingest/jobs?limit=100"
assert_status "$RESP_STATUS" "200"

log_test 30 "Get job by ID"
if [ -n "$JOB_ID" ]; then
    do_request GET "/ingest/jobs/$JOB_ID"
    assert_status "$RESP_STATUS" "200"
    assert_json_exists "$RESP_BODY" ".job" "Has job"
    assert_json_exists "$RESP_BODY" ".errors" "Has errors list"
else
    skip "No job_id available"
fi

log_test 31 "Get job — not found"
do_request GET "/ingest/jobs/$RANDOM_UUID"
assert_status "$RESP_STATUS" "404"

log_test 32 "Get job — invalid UUID"
do_request GET "/ingest/jobs/not-a-uuid"
assert_status "$RESP_STATUS" "422"

log_test 33 "Get job — has errors array"
if [ -n "$JOB_ID" ]; then
    do_request GET "/ingest/jobs/$JOB_ID"
    assert_status "$RESP_STATUS" "200"
    assert_json_type "$RESP_BODY" ".errors" "array" "Errors is array"
else
    skip "No job_id available"
fi

# ============================================================================
# Section E: Retry (Tests 34-39)
# ============================================================================
printf "\n${BOLD}=== Section E: Retry ===${NC}\n"

log_test 34 "Retry job with failures"
if [ -n "$JOB_ID" ]; then
    do_request POST "/ingest/jobs/$JOB_ID/retry"
    assert_status "$RESP_STATUS" "200"
    assert_json_exists "$RESP_BODY" ".message" "Has message"
    assert_json_exists "$RESP_BODY" ".reports" "Has reports"
else
    skip "No job_id available"
fi

log_test 35 "Retry job no failures"
if [ -n "$JOB_ID" ]; then
    do_request POST "/ingest/jobs/$JOB_ID/retry"
    assert_status "$RESP_STATUS" "200"
    assert_json_exists "$RESP_BODY" ".message" "Has message"
else
    skip "No job_id available"
fi

log_test 36 "Retry non-existent job"
do_request POST "/ingest/jobs/$RANDOM_UUID/retry"
assert_status "$RESP_STATUS" "404"

log_test 37 "Retry invalid UUID"
do_request POST "/ingest/jobs/not-a-uuid/retry"
assert_status "$RESP_STATUS" "422"

log_test 38 "Retry completed job"
if [ -n "$JOB_ID" ]; then
    do_request POST "/ingest/jobs/$JOB_ID/retry"
    assert_status "$RESP_STATUS" "200"
    assert_json_type "$RESP_BODY" ".reports" "array" "Reports is array"
else
    skip "No job_id available"
fi

log_test 39 "Retry running job (best effort)"
if [ -n "$JOB_ID" ]; then
    do_request POST "/ingest/jobs/$JOB_ID/retry"
    assert_status "$RESP_STATUS" "200"
else
    skip "No job_id available"
fi

# ============================================================================
# Section F: Embed & Enrich (Tests 40-49)
# ============================================================================
printf "\n${BOLD}=== Section F: Embed & Enrich ===${NC}\n"

log_test 40 "Embed pending chunks"
do_request POST "/ingest/embed"
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".count" "Has count"

log_test 41 "Embed no pending"
do_request POST "/ingest/embed"
assert_status "$RESP_STATUS" "200"
assert_json "$RESP_BODY" ".count" "0" "Count is 0"

log_test 42 "Embed idempotent (run twice)"
do_request POST "/ingest/embed"
assert_status "$RESP_STATUS" "200"
assert_json "$RESP_BODY" ".count" "0" "Count is still 0"

log_test 43 "Enrich default"
do_request POST "/ingest/enrich" '{}'
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".count" "Has count"

log_test 44 "Enrich type=summary"
do_request POST "/ingest/enrich" '{"type": "summary"}'
assert_status "$RESP_STATUS" "200"

log_test 45 "Enrich type=entities"
do_request POST "/ingest/enrich" '{"type": "entities"}'
assert_status "$RESP_STATUS" "200"

log_test 46 "Enrich type=keywords"
do_request POST "/ingest/enrich" '{"type": "keywords"}'
assert_status "$RESP_STATUS" "200"

log_test 47 "Enrich force=true"
do_request POST "/ingest/enrich" '{"force": true}'
assert_status "$RESP_STATUS" "200"

log_test 48 "Enrich unknown type"
do_request POST "/ingest/enrich" '{"type": "nonexistent"}'
assert_status "$RESP_STATUS" "200"
assert_json "$RESP_BODY" ".count" "0" "Count is 0 for unknown type"

log_test 49 "Enrich no body"
do_request_no_body POST "/ingest/enrich"
assert_status "$RESP_STATUS" "422"

# ============================================================================
# Section G: Documents (Tests 50-63)
# ============================================================================
printf "\n${BOLD}=== Section G: Documents ===${NC}\n"

log_test 50 "List docs default"
do_request GET "/ingest/documents"
assert_status "$RESP_STATUS" "200"
assert_json_type "$RESP_BODY" "." "array" "Response is array"
DOC_ID=$(echo "$RESP_BODY" | jq -r '.[0].id // empty' 2>/dev/null || echo "")
if [ -n "$DOC_ID" ]; then
    printf "  ${CYAN}INFO${NC} Stored doc_id=%s\n" "$DOC_ID"
fi

log_test 51 "List docs limit=5"
do_request GET "/ingest/documents?limit=5"
assert_status "$RESP_STATUS" "200"
assert_json_length_lte "$RESP_BODY" "." "5" "Max 5 items"

log_test 52 "List docs offset=0"
do_request GET "/ingest/documents?offset=0"
assert_status "$RESP_STATUS" "200"

log_test 53 "List docs status=completed"
do_request GET "/ingest/documents?status=completed"
assert_status "$RESP_STATUS" "200"
# Verify all returned docs have status=completed
COMPLETED_CHECK=$(echo "$RESP_BODY" | jq '[.[] | select(.status != "completed")] | length' 2>/dev/null || echo "0")
if [ "$COMPLETED_CHECK" = "0" ]; then
    pass "All returned docs are completed"
else
    fail "Some docs are not completed"
fi

log_test 54 "List docs status=failed"
do_request GET "/ingest/documents?status=failed"
assert_status "$RESP_STATUS" "200"

log_test 55 "List docs status=pending"
do_request GET "/ingest/documents?status=pending"
assert_status "$RESP_STATUS" "200"

log_test 56 "List docs invalid status"
do_request GET "/ingest/documents?status=invalid"
assert_status "$RESP_STATUS" "400"

log_test 57 "List docs empty status"
do_request GET "/ingest/documents?status="
assert_status "$RESP_STATUS" "400"

log_test 58 "List docs limit=0"
do_request GET "/ingest/documents?limit=0"
assert_status "$RESP_STATUS" "422"

log_test 59 "List docs limit=101"
do_request GET "/ingest/documents?limit=101"
assert_status "$RESP_STATUS" "422"

log_test 60 "List docs limit=100"
do_request GET "/ingest/documents?limit=100"
assert_status "$RESP_STATUS" "200"

log_test 61 "Get document by ID"
if [ -n "$DOC_ID" ]; then
    do_request GET "/ingest/documents/$DOC_ID"
    assert_status "$RESP_STATUS" "200"
    assert_json_exists "$RESP_BODY" ".document" "Has document"
    assert_json_exists "$RESP_BODY" ".chunks" "Has chunks"
else
    skip "No doc_id available"
fi

log_test 62 "Get doc not found"
do_request GET "/ingest/documents/$RANDOM_UUID"
assert_status "$RESP_STATUS" "404"

log_test 63 "Get doc invalid UUID"
do_request GET "/ingest/documents/not-a-uuid"
assert_status "$RESP_STATUS" "422"

# ============================================================================
# Section I: Search (Tests 69-88) — Run BEFORE reset
# ============================================================================
printf "\n${BOLD}=== Section I: Search ===${NC}\n"

log_test 69 "Simple search"
do_request POST "/retrieve/search" '{"query": "test"}'
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".results" "Has results"
assert_json_exists "$RESP_BODY" ".query_id" "Has query_id"
QUERY_ID=$(echo "$RESP_BODY" | jq -r '.query_id' 2>/dev/null || echo "")
if [ -n "$QUERY_ID" ]; then
    printf "  ${CYAN}INFO${NC} Stored query_id=%s\n" "$QUERY_ID"
fi

log_test 70 "Search top_k=1"
do_request POST "/retrieve/search" '{"query": "test", "top_k": 1}'
assert_status "$RESP_STATUS" "200"
assert_json_length_lte "$RESP_BODY" ".results" "1" "Max 1 result"

log_test 71 "Search top_k=100"
do_request POST "/retrieve/search" '{"query": "test", "top_k": 100}'
assert_status "$RESP_STATUS" "200"

log_test 72 "Search top_k=0 (invalid)"
do_request POST "/retrieve/search" '{"query": "test", "top_k": 0}'
assert_status "$RESP_STATUS" "422"

log_test 73 "Search top_k=101 (invalid)"
do_request POST "/retrieve/search" '{"query": "test", "top_k": 101}'
assert_status "$RESP_STATUS" "422"

log_test 74 "Search top_k=-1 (invalid)"
do_request POST "/retrieve/search" '{"query": "test", "top_k": -1}'
assert_status "$RESP_STATUS" "422"

log_test 75 "Search threshold=0.0"
do_request POST "/retrieve/search" '{"query": "test", "score_threshold": 0.0}'
assert_status "$RESP_STATUS" "200"

log_test 76 "Search threshold=1.0"
do_request POST "/retrieve/search" '{"query": "test", "score_threshold": 1.0}'
assert_status "$RESP_STATUS" "200"

log_test 77 "Search threshold=-0.1 (invalid)"
do_request POST "/retrieve/search" '{"query": "test", "score_threshold": -0.1}'
assert_status "$RESP_STATUS" "422"

log_test 78 "Search threshold=1.1 (invalid)"
do_request POST "/retrieve/search" '{"query": "test", "score_threshold": 1.1}'
assert_status "$RESP_STATUS" "422"

log_test 79 "Search with collection"
do_request POST "/retrieve/search" '{"query": "test", "collection": "opiko_test"}'
assert_status "$RESP_STATUS" "200"

log_test 80 "Search with source filter"
do_request POST "/retrieve/search" '{"query": "test", "filters": {"source": "/data"}}'
assert_status "$RESP_STATUS" "200"

log_test 81 "Search with file_type filter"
do_request POST "/retrieve/search" '{"query": "test", "filters": {"file_type": "pdf"}}'
assert_status "$RESP_STATUS" "200"

log_test 82 "Search with date filters"
do_request POST "/retrieve/search" '{"query": "test", "filters": {"date_from": "2024-01-01T00:00:00Z"}}'
assert_status "$RESP_STATUS" "200"

log_test 83 "Search with custom_tags"
do_request POST "/retrieve/search" '{"query": "test", "filters": {"custom_tags": ["legal"]}}'
assert_status "$RESP_STATUS" "200"

log_test 84 "Search with metadata filter"
do_request POST "/retrieve/search" '{"query": "test", "filters": {"metadata": {"key": "val"}}}'
assert_status "$RESP_STATUS" "200"

log_test 85 "Search all filters combined"
do_request POST "/retrieve/search" '{"query": "RAG pipeline", "top_k": 5, "score_threshold": 0.3, "collection": "opiko_test", "filters": {"source": "tests/", "file_type": "text", "date_from": "2024-01-01T00:00:00Z", "date_to": "2027-12-31T23:59:59Z", "custom_tags": ["test"], "metadata": {"env": "test"}}}'
assert_status "$RESP_STATUS" "200"

log_test 86 "Search missing query"
do_request POST "/retrieve/search" '{}'
assert_status "$RESP_STATUS" "422"

log_test 87 "Search empty query"
do_request POST "/retrieve/search" '{"query": ""}'
assert_status "$RESP_STATUS" "200"

log_test 88 "Search no body"
do_request_no_body POST "/retrieve/search"
assert_status "$RESP_STATUS" "422"

# ============================================================================
# Section J: Search History (Tests 89-96) — Run after search
# ============================================================================
printf "\n${BOLD}=== Section J: Search History ===${NC}\n"

log_test 89 "History default"
do_request GET "/retrieve/history"
assert_status "$RESP_STATUS" "200"
assert_json_type "$RESP_BODY" "." "array" "Response is array"

log_test 90 "History limit=5"
do_request GET "/retrieve/history?limit=5"
assert_status "$RESP_STATUS" "200"
assert_json_length_lte "$RESP_BODY" "." "5" "Max 5 items"

log_test 91 "History offset=0"
do_request GET "/retrieve/history?offset=0"
assert_status "$RESP_STATUS" "200"

log_test 92 "History limit=0 (invalid)"
do_request GET "/retrieve/history?limit=0"
assert_status "$RESP_STATUS" "422"

log_test 93 "History limit=101 (invalid)"
do_request GET "/retrieve/history?limit=101"
assert_status "$RESP_STATUS" "422"

log_test 94 "Get search log by ID"
if [ -n "$QUERY_ID" ]; then
    do_request GET "/retrieve/history/$QUERY_ID"
    assert_status "$RESP_STATUS" "200"
    assert_json_exists "$RESP_BODY" ".query_id" "Has query_id"
    assert_json_exists "$RESP_BODY" ".query_text" "Has query_text"
else
    skip "No query_id available"
fi

log_test 95 "Get log not found"
do_request GET "/retrieve/history/$RANDOM_UUID"
assert_status "$RESP_STATUS" "404"

log_test 96 "Get log invalid UUID"
do_request GET "/retrieve/history/not-a-uuid"
assert_status "$RESP_STATUS" "422"

# ============================================================================
# Section H: Reset (Tests 64-68) — DESTRUCTIVE, runs after search tests
# ============================================================================
printf "\n${BOLD}=== Section H: Reset (DESTRUCTIVE) ===${NC}\n"

log_test 65 "Reset confirm=false"
do_request POST "/ingest/reset" '{"confirm": false}'
assert_status "$RESP_STATUS" "400"

log_test 66 "Reset no body"
do_request_no_body POST "/ingest/reset"
assert_status "$RESP_STATUS" "422"

log_test 67 "Reset missing confirm"
do_request POST "/ingest/reset" '{}'
assert_status "$RESP_STATUS" "422"

log_test 68 "Reset non-boolean confirm"
do_request POST "/ingest/reset" '{"confirm": "yes"}'
assert_status "$RESP_STATUS" "422"

log_test 64 "Reset confirm=true"
do_request POST "/ingest/reset" '{"confirm": true}'
assert_status "$RESP_STATUS" "200"
assert_json_exists "$RESP_BODY" ".message" "Has message"

# ============================================================================
# Section K: CLI Commands (Tests 97-108)
# ============================================================================
printf "\n${BOLD}=== Section K: CLI Commands ===${NC}\n"

log_test 97 "Version check"
CLI_OUT=$(uv run opiko --version 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'version|[0-9]+\.[0-9]+'; then
    pass "Prints version"
else
    fail "No version output: $CLI_OUT"
fi

log_test 98 "Health check"
CLI_OUT=$(uv run opiko health 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'healthy|postgresql|status'; then
    pass "Shows store health"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 99 "Ingest validate"
CLI_OUT=$(uv run opiko ingest validate 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'healthy|valid|postgresql|status'; then
    pass "Shows validation"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 100 "Ingest run file"
CLI_OUT=$(uv run opiko ingest run --source tests/manual/test_data/sample.txt 2>&1 || true)
CLI_JOB_ID=$(echo "$CLI_OUT" | grep -oE '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' | head -1 || echo "")
if [ -n "$CLI_JOB_ID" ]; then
    pass "Job created: $CLI_JOB_ID"
else
    # May still succeed without UUID in output
    if echo "$CLI_OUT" | grep -qiE 'complet|success|job|ingest'; then
        pass "Ingest completed (no UUID in output)"
    else
        fail "No job report: $CLI_OUT"
    fi
fi

log_test 101 "Ingest run directory"
CLI_OUT=$(uv run opiko ingest run --source tests/manual/test_data/ 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'complet|success|job|ingest|document'; then
    pass "Directory ingest completed"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 102 "Ingest status list"
CLI_OUT=$(uv run opiko ingest status 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'job|status|complet|running|id'; then
    pass "Lists jobs"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 103 "Ingest status by ID"
if [ -n "$CLI_JOB_ID" ]; then
    CLI_OUT=$(uv run opiko ingest status "$CLI_JOB_ID" 2>&1 || true)
    if echo "$CLI_OUT" | grep -qiE 'job|status|complet|running|error'; then
        pass "Shows job detail"
    else
        fail "Unexpected output: $CLI_OUT"
    fi
else
    skip "No CLI job_id available"
fi

log_test 104 "Ingest embed"
CLI_OUT=$(uv run opiko ingest embed 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'embed|chunk|count|complet'; then
    pass "Embed output"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 105 "Ingest enrich --type summary"
CLI_OUT=$(uv run opiko ingest enrich --type summary 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'enrich|count|complet|summary'; then
    pass "Enrich output"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 106 "Retrieve search"
CLI_OUT=$(uv run opiko retrieve search "what is RAG?" 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'result|score|chunk|search|query|found'; then
    pass "Search results shown"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 107 "Retrieve search with flags"
CLI_OUT=$(uv run opiko retrieve search "test" --top-k 3 --threshold 0.5 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'result|score|chunk|search|query|found'; then
    pass "Filtered search results"
else
    fail "Unexpected output: $CLI_OUT"
fi

log_test 108 "Retrieve history"
CLI_OUT=$(uv run opiko retrieve history --limit 5 2>&1 || true)
if echo "$CLI_OUT" | grep -qiE 'history|query|search|log|id'; then
    pass "History listed"
else
    fail "Unexpected output: $CLI_OUT"
fi

# ============================================================================
# Summary
# ============================================================================
printf "\n${BOLD}============================================================${NC}\n"
printf "${BOLD}Test Summary${NC}\n"
printf "============================================================\n"
printf "  Total:   %d\n" "$TOTAL"
printf "  ${GREEN}Passed:  %d${NC}\n" "$PASS"
printf "  ${RED}Failed:  %d${NC}\n" "$FAIL"
printf "  ${YELLOW}Skipped: %d${NC}\n" "$SKIP"
printf "============================================================\n"
printf "Finished: %s\n" "$(date)"

if [ "$FAIL" -gt 0 ]; then
    exit 1
fi
