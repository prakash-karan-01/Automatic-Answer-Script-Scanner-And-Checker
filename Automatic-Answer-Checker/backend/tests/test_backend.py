"""Run from the backend folder:  python -m unittest discover tests -v"""
import io
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app                                   # noqa: E402
from config import Config                                    # noqa: E402
from pipeline.preprocess import estimate_skew, preprocess    # noqa: E402
from pipeline.rubric import parse_rubric                     # noqa: E402
from pipeline.scoring import TfidfSimilarity, confidence, marks_from_similarity  # noqa: E402
from pipeline.segment import group_lines_by_marker, split_by_markers  # noqa: E402
from pipeline.lines import chunk_line, extract_lines, split_lines     # noqa: E402
from pipeline.ocr import OCRUnavailable, TrOCREngine                  # noqa: E402
from pipeline.rubric import Question                                  # noqa: E402


class TestConfig(Config):
    OCR_ENGINE = "mock"
    SIMILARITY = "tfidf"


def text_image(angle=0.0):
    img = np.full((600, 800, 3), 255, np.uint8)
    for y in range(80, 540, 50):
        cv2.putText(img, "the quick brown fox jumps over the lazy dog", (40, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    if angle:
        m = cv2.getRotationMatrix2D((400, 300), angle, 1.0)
        img = cv2.warpAffine(img, m, (800, 600), borderValue=(255, 255, 255))
    return img


class RubricTests(unittest.TestCase):
    def test_even_split_with_remainder(self):
        qs = parse_rubric("Q1: a\nQ2: b\nQ3: c", 10, 3)
        self.assertEqual([q.max for q in qs], [3, 3, 4])
        self.assertEqual(qs[0].expected, "a")

    def test_explicit_marks(self):
        qs = parse_rubric("Q1: a (6 marks)\nQ2: b (4 marks)", 10, 2)
        self.assertEqual([q.max for q in qs], [6, 4])

    def test_marks_must_match_total(self):
        with self.assertRaises(ValueError):
            parse_rubric("Q1: a (6 marks)\nQ2: b (3 marks)", 10, 2)

    def test_line_count_must_match(self):
        with self.assertRaises(ValueError):
            parse_rubric("Q1: a", 10, 2)


class SegmentTests(unittest.TestCase):
    def test_split(self):
        out = split_by_markers("Q1. stack is lifo\nmore text\nAns 2: queue is fifo", 3)
        self.assertEqual(out[1], "stack is lifo\nmore text")
        self.assertEqual(out[2], "queue is fifo")
        self.assertEqual(out[3], "")


class PreprocessTests(unittest.TestCase):
    def test_skew_is_found_and_output_is_binary(self):
        self.assertEqual(estimate_skew(255 - cv2.threshold(
            cv2.cvtColor(text_image(), cv2.COLOR_BGR2GRAY), 128, 255, cv2.THRESH_BINARY)[1]), 0.0)
        tilted = text_image(4)
        ink = 255 - cv2.threshold(cv2.cvtColor(tilted, cv2.COLOR_BGR2GRAY), 128, 255, cv2.THRESH_BINARY)[1]
        self.assertAlmostEqual(abs(estimate_skew(ink)), 4, delta=1)
        out = preprocess(tilted)
        self.assertEqual(out.ndim, 2)
        self.assertTrue(set(np.unique(out)) <= {0, 255})


def ruled_page(n_lines=5, ruled=True):
    img = np.full((700, 900, 3), 255, np.uint8)
    if ruled:
        for y in range(40, 700, 45):
            cv2.line(img, (0, y), (900, y), (170, 170, 170), 1)
    for i in range(n_lines):
        cv2.putText(img, "the quick brown fox jumps over the lazy dog", (30, 100 + i * 110),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2)
    return img


class LineTests(unittest.TestCase):
    def test_finds_every_line_even_on_ruled_paper(self):
        for ruled in (False, True):
            lines = extract_lines(preprocess(ruled_page(5, ruled)))
            self.assertEqual(len(lines), 5, f"ruled={ruled}")

    def test_long_lines_are_chunked_and_crops_are_black_on_white(self):
        binary = preprocess(ruled_page(1, False))
        band = split_lines(binary)[0]
        chunks = chunk_line(band)
        self.assertGreaterEqual(len(chunks), 2)
        for c in chunks:
            self.assertLessEqual(c.shape[1], 8 * band.shape[0] + 200)   # one word of slack
            self.assertGreater(np.mean(c), 200)                          # mostly white

    def test_blank_page_has_no_lines(self):
        self.assertEqual(extract_lines(np.full((500, 500), 255, np.uint8)), [])


class GroupingTests(unittest.TestCase):
    def test_group_lines(self):
        lines = [("Name Aarav", 0.9), ("Q1. stack is lifo", 0.9), ("last in first out", 0.7),
                 ("Ans 2 queue is fifo", 0.5)]
        g = group_lines_by_marker(lines, 3)
        self.assertEqual(g[1], [("stack is lifo", 0.9), ("last in first out", 0.7)])
        self.assertEqual(g[2], [("queue is fifo", 0.5)])
        self.assertEqual(g[3], [])


class TrOCREngineTests(unittest.TestCase):
    """The model itself is not run here (it needs torch and a download).
    We replace it with a fake reader to test everything around it."""

    def make_engine(self, reply):
        engine = TrOCREngine.__new__(TrOCREngine)
        engine._recognize = lambda images: [reply(i) for i in range(len(images))]
        return engine

    def test_answers_are_built_from_markers_and_confidences(self):
        page = preprocess(ruled_page(3, False))
        n_chunks = sum(len(line) for line in extract_lines(page))
        self.assertGreaterEqual(n_chunks, 3)
        # Make the first chunk of each line say Q1 / Q2 / nothing, others plain text.
        starts, seen = [], 0
        for line in extract_lines(page):
            starts.append(seen)
            seen += len(line)
        words = {starts[0]: ("Q1 stack", 0.9), starts[1]: ("Q2 queue", 0.4)}
        engine = self.make_engine(lambda i: words.get(i, ("more", 0.8)))
        qs = [Question(1, 10, "x"), Question(2, 10, "y"), Question(3, 10, "z")]
        out = engine.read_answers([page], qs)
        self.assertTrue(out[1][0].startswith("stack"))
        self.assertTrue(out[2][0].startswith("queue"))
        self.assertEqual(out[3], ("", 0.0))
        self.assertGreater(out[1][1], out[2][1])

    def test_missing_packages_give_a_clear_error(self):
        try:
            TrOCREngine()
        except OCRUnavailable as exc:
            self.assertIn("pip install", str(exc))


class ScoringTests(unittest.TestCase):
    def test_closer_answers_score_higher(self):
        s = TfidfSimilarity()
        key = "A stack follows last in first out order using push and pop"
        good = s.similarity("stack follows last in first out using push and pop", key)
        weak = s.similarity("a stack is a data structure", key)
        none = s.similarity("", key)
        self.assertGreater(good, weak)
        self.assertGreater(weak, none)

    def test_marks_mapping(self):
        self.assertEqual(marks_from_similarity(0.0, 10, 0.1, 0.6)[0], 0)
        self.assertEqual(marks_from_similarity(0.9, 10, 0.1, 0.6)[0], 10)
        self.assertEqual(marks_from_similarity(0.35, 10, 0.1, 0.6)[0], 5)

    def test_confidence_lower_for_middle_scores_and_blur(self):
        self.assertGreater(confidence(0.9, 1.0, "x"), confidence(0.9, 0.5, "x"))
        self.assertGreater(confidence(0.9, 0.5, "x"), confidence(0.5, 0.5, "x"))
        self.assertEqual(confidence(0.9, 1.0, ""), 0.1)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app(TestConfig).test_client()

    def post(self, files, **over):
        data = {"total": "40", "qcount": "2",
                "rubric": "Q1: Defines a stack and states LIFO order\nQ2: Explains push and pop with an example"}
        data.update(over)
        data["scripts"] = [(io.BytesIO(cv2.imencode(".png", text_image())[1].tobytes()), n) for n in files]
        return self.client.post("/api/check", data=data, content_type="multipart/form-data")

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").get_json()["ocr"], "mock")

    def test_end_to_end_shape(self):
        r = self.post(["aarav_sen.png", "ishita-roy.jpg"])
        self.assertEqual(r.status_code, 200)
        results = r.get_json()["results"]
        self.assertEqual([x["name"] for x in results], ["Aarav Sen", "Ishita Roy"])
        q = results[0]["questions"]
        self.assertEqual([x["max"] for x in q], [20, 20])
        for item in q:
            self.assertTrue(0 <= item["awarded"] <= item["max"])
            self.assertTrue(0 <= item["confidence"] <= 1)
            self.assertIn("text", item)

    def test_same_input_gives_same_result(self):
        a = self.post(["aarav_sen.png"]).get_json()
        b = self.post(["aarav_sen.png"]).get_json()
        self.assertEqual(a, b)

    def test_errors_are_readable(self):
        self.assertIn("No scripts", self.client.post("/api/check", data={}).get_json()["error"])
        self.assertIn("not supported", self.post(["notes.txt"]).get_json()["error"])
        r = self.post(["a.png"], qcount="3")
        self.assertEqual(r.status_code, 400)
        self.assertIn("one line per question", r.get_json()["error"])
        self.assertEqual(self.post(["a.png"], total="abc").status_code, 400)

    def test_serves_frontend(self):
        for url in ("/", "/style.css"):
            with self.client.get(url) as resp:
                self.assertEqual(resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
