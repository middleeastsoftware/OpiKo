# OpiKo RAG Enhancements — What They Do and Why They Matter

## What is OpiKo?

OpiKo is a knowledge search system. You feed it documents (PDFs, Word files, web pages), and it lets you search through them using natural language questions — not just keyword matching. Think of it as a smart librarian that reads all your documents and can find the most relevant passages when you ask a question.

These enhancements make OpiKo significantly better at finding the right information.

---

## The Enhancements

### 1. Smarter Question Understanding (Query Transformation)

**What it does:** Before searching, OpiKo rewrites your question to be more search-friendly.

**Why it matters:** People ask questions casually — "whats wrong with auth?" — but documents use formal language. The system rewrites this to "What authentication and authorization issues exist?" to get better matches.

**Before:** Your exact words are used to search → misses relevant results
**After:** Question is cleaned up and made precise → finds more relevant results

**How to enable:** `OPIKO_PRE_RETRIEVE_ENABLED=true`

---

### 2. Hypothetical Answer Search (HyDE)

**What it does:** Instead of searching with your question, OpiKo first imagines what a good answer would look like, then searches for documents similar to that imagined answer.

**Why it matters:** Questions and answers use different words. "What's the refund policy?" doesn't contain words like "30-day return window" — but the answer does. By searching for the imagined answer, we find better matches.

**Before:** Search for "What's the refund policy?" → misses documents that say "returns within 30 days"
**After:** Search for imagined answer about return windows → finds the actual policy

**How to enable:** `OPIKO_PRE_RETRIEVE_STRATEGY=hyde`

---

### 3. Multi-Angle Search (Multi-Query Expansion)

**What it does:** Generates 3-5 different versions of your question, searches with each one, and combines all the results.

**Why it matters:** One question can mean different things. "How do we handle errors?" could mean error handling in code, error messages for users, or error logging. By searching multiple variations, we catch all the relevant angles.

**Before:** Single search might miss some perspectives
**After:** Multiple searches cover all angles, combined intelligently

**How to enable:** `OPIKO_PRE_RETRIEVE_STRATEGY=multi_query`

---

### 4. Smart Question Routing

**What it does:** Automatically figures out whether your question needs semantic search (understanding meaning), keyword search (exact terms), or both.

**Why it matters:** Searching for "error code ERR-4523" shouldn't use meaning-based search — it should look for that exact string. Asking "what causes login failures?" should use meaning-based search. Routing picks the right approach automatically.

**Before:** Every question uses the same search strategy
**After:** Each question gets the search strategy that works best for it

**How to enable:** `OPIKO_ROUTE_ENABLED=true`

---

### 5. Combined Search (Hybrid Dense + Keyword)

**What it does:** Runs both meaning-based search AND traditional keyword search at the same time, then intelligently merges the results.

**Why it matters:** Meaning-based search is great for concepts but misses exact terms. Keyword search finds exact matches but misses synonyms. Combining both gives the best of both worlds.

**Before:** Only meaning-based search (misses exact term matches)
**After:** Both meaning AND keyword search, merged for best results

**How to enable:** `OPIKO_RETRIEVE_HYBRID_ENABLED=true`

---

### 6. Parent-Child Document Splitting

**What it does:** Splits documents into small pieces for precise searching, but keeps track of the larger sections they came from. When a small piece matches, OpiKo can return the full section for complete context.

**Why it matters:** Small text pieces are better for finding exact matches, but reading them alone is like reading a sentence out of context. This feature gives you the matching sentence AND the full paragraph/section around it.

**Before:** Get a small matching fragment, missing surrounding context
**After:** Get the precise match PLUS the full section for complete understanding

**How to enable:** `OPIKO_CHUNKING_PARENT_CHILD_ENABLED=true` and `OPIKO_RETRIEVE_PARENT_EXPANSION=true`

---

### 7. Document-Aware Splitting (Contextual Chunking)

**What it does:** When splitting documents into searchable pieces, OpiKo adds the document name to each piece so the search engine knows which document each piece came from.

**Why it matters:** A sentence like "this policy applies to all employees" means nothing without knowing it comes from "Employee Handbook." Adding that context makes the search engine understand each piece better.

**Before:** Text pieces lose their document context during splitting
**After:** Each piece knows which document it belongs to → better search results

**How to enable:** `OPIKO_CHUNKING_CONTEXTUAL_ENABLED=true`

---

### 8. Smart Result Merging

**What it does:** When multiple consecutive pieces from the same document match your question, OpiKo merges them into one coherent result instead of showing you overlapping fragments.

**Why it matters:** Imagine searching for "OAuth grant types" and getting three separate results that each cover part of the same section. Instead, you get one clean, complete result covering the whole topic.

**Before:** Three overlapping fragments from the same section
**After:** One clean, merged result with complete information

**How to enable:** `OPIKO_REFINE_MERGE_ENABLED=true`

---

### 9. Knowledge-Boosted Results (Entity/Keyword Boosting)

**What it does:** OpiKo extracts important entities (names, technologies, concepts) and keywords from each document piece. When your question mentions these same entities, those results get boosted higher.

**Why it matters:** If you ask about "PostgreSQL performance" and a document piece has been tagged with the entity "PostgreSQL," it gets a relevance boost — even if the semantic similarity alone wouldn't rank it highest.

**Before:** Rankings based only on meaning similarity
**After:** Rankings also consider entity and keyword matches

**How to enable:** `OPIKO_REFINE_ENTITY_BOOST_ENABLED=true`

---

### 10. Multi-Stage Result Ranking

**What it does:** Instead of using one ranking method, OpiKo can run multiple ranking stages in sequence — a fast initial ranking followed by a more accurate (but slower) final ranking.

**Why it matters:** Like a hiring process: first screen 100 resumes quickly, then carefully interview the top 20. The fast first pass narrows candidates efficiently, the careful second pass ensures the best results rise to the top.

**Before:** Single ranking pass
**After:** Fast first pass → precise second pass → best results

**How to enable:** `OPIKO_REFINE_RERANK_STAGES='[{"provider":"cross_encoder","top_n":15},{"provider":"cohere","top_n":5}]'`

---

### 11. Context Compression

**What it does:** After finding relevant document pieces, OpiKo uses AI to extract only the sentences that directly answer your question, removing filler text.

**Why it matters:** A relevant document piece might be 500 words but only 2 sentences actually answer your question. Compression keeps just those 2 sentences, saving time and reducing noise.

**Before:** Full document pieces with lots of irrelevant text
**After:** Only the sentences that matter for your question

**How to enable:** `OPIKO_REFINE_COMPRESS_ENABLED=true`

---

## Quick Reference

| Feature | What it does | Env Variable | Default |
|---------|-------------|--------------|---------|
| Query Rewriting | Rewrites questions for better search | `OPIKO_PRE_RETRIEVE_ENABLED=true` | Off |
| HyDE | Searches using imagined answers | `OPIKO_PRE_RETRIEVE_STRATEGY=hyde` | rewrite |
| Multi-Query | Searches multiple question variations | `OPIKO_PRE_RETRIEVE_STRATEGY=multi_query` | rewrite |
| Query Routing | Picks best search strategy per question | `OPIKO_ROUTE_ENABLED=true` | Off |
| Hybrid Search | Combines meaning + keyword search | `OPIKO_RETRIEVE_HYBRID_ENABLED=true` | Off |
| Parent-Child Chunks | Small chunks with large context | `OPIKO_CHUNKING_PARENT_CHILD_ENABLED=true` | Off |
| Contextual Chunking | Adds document name to chunks | `OPIKO_CHUNKING_CONTEXTUAL_ENABLED=true` | Off |
| Chunk Merging | Merges adjacent matching pieces | `OPIKO_REFINE_MERGE_ENABLED=true` | Off |
| Entity Boosting | Boosts results matching query entities | `OPIKO_REFINE_ENTITY_BOOST_ENABLED=true` | Off |
| Multi-Stage Ranking | Multiple ranking passes | `OPIKO_REFINE_RERANK_STAGES='[...]'` | Off |
| Compression | Extracts only relevant sentences | `OPIKO_REFINE_COMPRESS_ENABLED=true` | Off |

All features are **off by default** — your existing setup continues to work exactly as before. Enable features one at a time to see their impact.
