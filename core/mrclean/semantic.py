"""Meaning-based candidates (including translations). Never auto-grouped or removed."""
import os

MODEL = os.environ.get("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")


def model_embed(texts):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise RuntimeError(
            "Semantic matching requires sentence-transformers. From the project root, "
            "install dependencies with `python -m pip install -r requirements.txt`."
        ) from error
    return SentenceTransformer(MODEL).encode(texts, batch_size=64)


def semantic_pairs(texts, threshold=0.85, top_k=5, embed=model_embed):
    valid = [(row, text) for row, text in enumerate(texts, 1)
             if isinstance(text, str) and text.strip()]
    if not valid:
        return []

    import faiss
    import numpy as np
    vectors = np.array(embed([text for _, text in valid]), dtype="float32")
    faiss.normalize_L2(vectors)
    index = faiss.IndexFlatIP(vectors.shape[1])  # exact search; inner product = cosine
    index.add(vectors)
    scores, ids = index.search(vectors, min(top_k + 1, len(valid)))
    pairs = {}
    for i, (row_scores, row_ids) in enumerate(zip(scores, ids)):
        for score, j in zip(row_scores, row_ids):
            if j >= 0 and j != i and score >= threshold:
                pairs[tuple(sorted((valid[i][0], valid[int(j)][0])))] = round(float(score), 3)
    return [{"rows": list(k), "score": v} for k, v in sorted(pairs.items())]
