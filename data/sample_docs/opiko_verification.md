# OpiKo Verification Corpus

## Retrieval Engine

The OpiKo retrieval engine uses a vector store called Qdrant. The default
similarity metric is cosine distance. In benchmark runs, the Zorblax indexing
module processed exactly 4200 documents per hour on a single worker node.

## Chunking Strategy

OpiKo splits documents using a recursive chunker with a default chunk size of
512 tokens and an overlap of 50 tokens. Semantic chunking is available as an
alternative strategy powered by the Chonkie library.

## Evaluation Metrics

Response quality in OpiKo is measured with RAGAS metrics: faithfulness,
answer relevancy, context precision, and context recall. A custom citation
accuracy metric verifies that bracketed markers like [1] point to real source
chunks. The target faithfulness threshold is 0.85.
