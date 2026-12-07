"""Stages 5 and 6: compare the answer with the model answer, then turn that into marks."""


class TfidfSimilarity:
    """Baseline: compares the words used. Cheap and needs no download, but it only
    notices shared words, not shared meaning."""
    name = "tfidf"
    low, high = 0.10, 0.60    # similarity at/below `low` gets 0 marks, at/above `high` gets full marks

    def similarity(self, a: str, b: str) -> float:
        if not a.strip() or not b.strip():
            return 0.0
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        try:
            m = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform([a, b])
        except ValueError:   # nothing left after removing common words
            return 0.0
        return float(cosine_similarity(m[0], m[1])[0, 0])


class SbertSimilarity:
    """Sentence embeddings: compares meaning, so 'last in, first out' matches 'LIFO'."""
    name = "sbert"
    low, high = 0.35, 0.85

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name)

    def similarity(self, a: str, b: str) -> float:
        if not a.strip() or not b.strip():
            return 0.0
        va, vb = self.model.encode([a, b], normalize_embeddings=True)
        return float(va @ vb)


def get_similarity(choice: str = "auto"):
    if choice in ("auto", "sbert"):
        try:
            return SbertSimilarity()
        except ImportError:
            if choice == "sbert":
                raise ValueError("Run: pip install sentence-transformers") from None
    if choice in ("auto", "tfidf"):
        return TfidfSimilarity()
    raise ValueError(f"Unknown SIMILARITY '{choice}'. Choose: auto, tfidf, sbert")


def marks_from_similarity(sim: float, max_marks: float, low: float, high: float):
    """Straight-line mapping from similarity to marks, rounded to the nearest 0.5.
    Returns (marks, fraction of full marks)."""
    frac = min(1.0, max(0.0, (sim - low) / (high - low)))
    marks = round(max_marks * frac * 2) / 2
    marks = int(marks) if float(marks).is_integer() else marks
    return marks, frac


def confidence(ocr_conf: float, frac: float, text: str) -> float:
    """How sure are we about this mark? (0 to 1)

    Mixes two things: how well the handwriting was read, and how clear-cut the score is.
    A score near 0 or full marks is clear-cut; one in the middle is a judgement call.
    This is a starting formula. Tune it later using the teacher's corrections."""
    if not text.strip():
        return 0.1
    clear_cut = abs(2 * frac - 1)
    return round(min(0.99, max(0.05, 0.6 * ocr_conf + 0.4 * (0.5 + 0.5 * clear_cut))), 3)
