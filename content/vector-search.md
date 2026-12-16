# Embeddings and Vector Search

An embedding is a list of numbers that represents the meaning of a text. Texts with similar meaning get vectors that point in similar directions, even when they share no words.

## Searching

The query is embedded with the same model as the documents, and the closest vectors are returned. Cosine similarity compares direction and ignores length; a value near 1 means very similar.

## Exact and approximate

Comparing the query with every vector is exact but slow on large collections. An approximate index trades a little accuracy for speed. HNSW walks a layered graph of neighbours: it is fast to query but uses more memory and takes longer to build. IVFFlat groups vectors into lists and searches only the nearest lists.

## Limits

Vector search can miss exact identifiers such as product codes or error numbers. Hybrid search adds keyword matching to cover them, and a reranker can then reorder the best candidates more carefully.
