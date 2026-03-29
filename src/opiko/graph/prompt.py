"""LLM message builder and graph context formatter."""

from __future__ import annotations

from typing import Any

from opiko.graph.models import GraphRelation

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = (
    "You are a knowledgeable assistant that answers questions using both "
    "document excerpts and a knowledge graph.\n\n"
    "Guidelines:\n"
    "- Use graph relationships to explain how entities are connected.\n"
    "- Do not invent entities or relations that are not present in the "
    "provided context.\n"
    "- When the context is incomplete, note the gaps rather than guessing.\n"
    "- Cite sources using [source: filename] format when available."
)

_MAX_EVIDENCE_CHARS = 200


# ---------------------------------------------------------------------------
# build_context_string
# ---------------------------------------------------------------------------


def build_context_string(
    entities: list[dict],
    relations: list[GraphRelation],
) -> str:
    """Format raw Neo4j entities and relations into a readable text block.

    Returns an empty string when both lists are empty.
    """
    if not entities and not relations:
        return ""

    parts: list[str] = []

    # --- Entities ---
    if entities:
        lines: list[str] = ["Entities:"]
        for ent in entities:
            name = ent.get("name", "")
            label = ent.get("label")
            desc = ent.get("description")
            source = ent.get("source_doc")

            entry = f"- {name}"
            if label:
                entry += f" ({label})"
            if desc:
                entry += f": {desc}"
            if source:
                entry += f" [source: {source}]"
            lines.append(entry)
        parts.append("\n".join(lines))

    # --- Relations ---
    if relations:
        lines = ["Relations:"]
        for rel in relations:
            entry = f"{rel.from_entity} {rel.relation_type} {rel.to_entity}"
            if rel.description:
                entry += f" ({rel.description})"
            if rel.evidence_text:
                evidence = rel.evidence_text
                if len(evidence) > _MAX_EVIDENCE_CHARS:
                    evidence = evidence[:_MAX_EVIDENCE_CHARS] + "..."
                entry += f' [evidence: "{evidence}"]'
            lines.append(entry)
        parts.append("\n".join(lines))

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# build_llm_messages
# ---------------------------------------------------------------------------

_HISTORY_CAP = 10
_GRAPH_ACK = "I understand the graph context and will use these entity relationships to inform my answer."
_CHUNKS_ACK = "I have reviewed all the provided context and am ready to answer."


def build_llm_messages(
    query: str,
    chunks: list[Any],
    query_graph_context: str | None = None,
    conversation_history: list[dict] | None = None,
    max_context_chars: int = 12000,
) -> list[dict]:
    """Build the full OpenAI-style message list for LLM generation.

    Parameters
    ----------
    query:
        The user's question.
    chunks:
        ``SearchResultItem`` objects with ``.content``, ``.source``,
        ``.section_title``, ``.page_number``, and ``.graph_context``.
    query_graph_context:
        Query-level graph context string (may be ``None``).
    conversation_history:
        Previous conversation turns.
    max_context_chars:
        Budget for chunk text; trailing chunks are omitted when exceeded.
    """
    messages: list[dict] = []

    # 1. System prompt
    messages.append({"role": "system", "content": SYSTEM_PROMPT})

    # 2–3. Query-level graph context
    if query_graph_context:
        messages.append({
            "role": "user",
            "content": f"Knowledge graph context:\n{query_graph_context}",
        })
        messages.append({"role": "assistant", "content": _GRAPH_ACK})

    # 4. Conversation history (last 10, user/assistant only)
    if conversation_history:
        valid = [
            m for m in conversation_history
            if m.get("role") in ("user", "assistant")
        ]
        for msg in valid[-_HISTORY_CAP:]:
            messages.append({"role": msg["role"], "content": msg["content"]})

    # 5. Chunk block
    if chunks:
        total_chars = 0
        chunk_blocks: list[str] = []
        omitted = 0

        for idx, chunk in enumerate(chunks):
            block_lines: list[str] = [f"[{idx + 1}] Source: {chunk.source}"]
            if chunk.section_title:
                block_lines.append(f"Section: {chunk.section_title}")
            if chunk.page_number is not None:
                block_lines.append(f"Page: {chunk.page_number}")
            block_lines.append("")
            block_lines.append(chunk.content)

            graph_ctx = getattr(chunk, "graph_context", None)
            if graph_ctx:
                block_lines.append("")
                block_lines.append("Graph context:")
                block_lines.append(graph_ctx)

            block = "\n".join(block_lines)

            if total_chars + len(block) > max_context_chars and chunk_blocks:
                omitted = len(chunks) - idx
                break

            chunk_blocks.append(block)
            total_chars += len(block)

        chunk_text = "\n---\n".join(chunk_blocks)
        if omitted > 0:
            chunk_text += f"\n[{omitted} more chunks omitted — context limit reached]"

        messages.append({"role": "user", "content": chunk_text})
        messages.append({"role": "assistant", "content": _CHUNKS_ACK})

    # 6. User query
    messages.append({"role": "user", "content": query})

    return messages
