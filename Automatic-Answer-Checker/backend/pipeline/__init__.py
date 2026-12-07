"""The checking pipeline. `check_scripts` runs every stage for every uploaded script."""
import re
import string
from pathlib import Path

from .clean import clean_text
from .preprocess import load_pages, preprocess
from .scoring import confidence, marks_from_similarity


def pretty_name(filename: str) -> str:
    stem = Path(filename).stem
    return string.capwords(re.sub(r"[_-]+", " ", stem))


def check_scripts(files, questions, engine, scorer):
    """files: list of (display_name, path on disk). Returns the JSON shape the frontend expects."""
    results = []
    for i, (name, path) in enumerate(files):
        pages = [preprocess(p) for p in load_pages(path)]                  # stage 1
        answers = engine.read_answers(pages, questions, seed=name)          # stages 2 and 3

        graded = []
        for q in questions:
            raw, ocr_conf = answers.get(q.no, ("", 0.0))
            text = clean_text(raw)                                          # stage 4
            sim = scorer.similarity(text, q.expected) if q.expected else 0.0  # stage 5
            awarded, frac = marks_from_similarity(sim, q.max, scorer.low, scorer.high)
            graded.append({                                                 # stage 6
                "no": q.no,
                "max": q.max,
                "awarded": awarded,
                "confidence": confidence(ocr_conf, frac, text) if q.expected else 0.1,
                "text": raw or "(nothing was read for this answer)",
                "expected": q.expected,
            })
        results.append({"name": pretty_name(name), "roll": f"Roll {i + 1:02d}", "questions": graded})
    return results
