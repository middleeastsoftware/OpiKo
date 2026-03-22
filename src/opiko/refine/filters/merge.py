"""Adjacent chunk merging filter for the refine pipeline."""

from __future__ import annotations

from collections import defaultdict

from opiko.retrieve.models import EnrichedResult


class AdjacentMerger:
    """Merge adjacent chunks from the same document.

    Chunks within ``max_distance`` index positions are grouped together.
    Each group is collapsed into a single result whose content is the
    concatenation of all member chunks and whose score is the maximum
    score in the group.
    """

    def __init__(self, max_distance: int = 1) -> None:
        self._max_distance = max_distance

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        if len(chunks) < 2:
            return chunks

        by_doc: dict[str, list[EnrichedResult]] = defaultdict(list)
        for c in chunks:
            by_doc[str(c.document_id)].append(c)

        merged: list[EnrichedResult] = []
        for doc_chunks in by_doc.values():
            sorted_chunks = sorted(doc_chunks, key=lambda c: c.chunk_index)
            groups: list[list[EnrichedResult]] = [[sorted_chunks[0]]]
            for c in sorted_chunks[1:]:
                if c.chunk_index - groups[-1][-1].chunk_index <= self._max_distance:
                    groups[-1].append(c)
                else:
                    groups.append([c])

            for group in groups:
                if len(group) == 1:
                    merged.append(group[0])
                else:
                    merged_content = "\n\n".join(c.content for c in group)
                    best = max(group, key=lambda c: c.score)
                    merged.append(
                        best.model_copy(
                            update={
                                "content": merged_content,
                                "chunk_index": group[0].chunk_index,
                            }
                        )
                    )

        return merged
