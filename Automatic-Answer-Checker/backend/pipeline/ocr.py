"""Stage 3: read the handwriting.

Every engine has the same method:
    read_answers(pages, questions, seed) -> {question no: (text, confidence 0..1)}
so a better engine can be dropped in without touching the rest of the pipeline.
"""
import os
import random
import shutil
import zlib

from .lines import extract_lines
from .segment import group_lines_by_marker, split_by_markers


class OCRUnavailable(RuntimeError):
    """The chosen engine is not installed or not ready."""


class MockEngine:
    """Demo engine. It does NOT read the image. It builds a believable student answer
    from the model answer (drops some words, sometimes adds '[unclear]') so you can
    test scoring, confidence and the review screen end to end."""
    name = "mock"

    def read_answers(self, pages, questions, seed=""):
        out = {}
        for q in questions:
            rng = random.Random(zlib.crc32(f"{seed}:{q.no}".encode()))
            words = q.expected.split()
            if not words:
                out[q.no] = ("", 0.3)
                continue
            keep_ratio = rng.choice([1.0, 0.85, 0.7, 0.5, 0.25, 0.0])
            k = int(round(len(words) * keep_ratio))
            idx = sorted(rng.sample(range(len(words)), k))
            kept = [words[i] for i in idx]
            conf = rng.uniform(0.78, 0.97)
            if kept and rng.random() < 0.25:
                kept[rng.randrange(len(kept))] = "[unclear]"
                conf -= 0.3
            out[q.no] = (" ".join(kept), max(conf, 0.2))
        return out


class TesseractEngine:
    """Real OCR with Tesseract. Good for neat or printed writing, weak on messy
    handwriting. Needs the Tesseract program installed (pip install pytesseract)."""
    name = "tesseract"

    def __init__(self):
        try:
            import pytesseract  # noqa: F401
        except ImportError as exc:
            raise OCRUnavailable("Run: pip install pytesseract") from exc
        if not shutil.which("tesseract"):
            raise OCRUnavailable("The Tesseract program is not installed or not on PATH.")

    def read_answers(self, pages, questions, seed=""):
        import pytesseract
        texts, confs = [], []
        for page in pages:
            data = pytesseract.image_to_data(page, output_type=pytesseract.Output.DICT)
            lines = {}
            for word, conf, blk, par, ln in zip(data["text"], data["conf"], data["block_num"],
                                               data["par_num"], data["line_num"]):
                if word.strip():
                    lines.setdefault((blk, par, ln), []).append(word)
                    if float(conf) >= 0:
                        confs.append(float(conf) / 100)
            texts.extend(" ".join(ws) for ws in lines.values())
        full = "\n".join(texts)
        mean_conf = sum(confs) / len(confs) if confs else 0.0
        answers = split_by_markers(full, len(questions))
        # One confidence per script for now; per-answer confidence comes with TrOCR.
        return {q.no: (answers.get(q.no, ""), mean_conf) for q in questions}


class TrOCREngine:
    """Handwriting reader based on Microsoft's TrOCR model (English handwriting).

    Steps: cut the page into lines and short chunks (lines.py) -> TrOCR reads each
    chunk -> lines are grouped into answers by their Q1, Q2 ... markers.

    The confidence of a chunk is how sure the model was about the words it wrote
    (the model's own probability for its output). The model is loaded on the first
    request, so the server still starts quickly."""
    name = "trocr"
    BATCH = 8

    def __init__(self, model_name: str | None = None):
        import importlib.util
        missing = [m for m in ("torch", "transformers", "PIL") if importlib.util.find_spec(m) is None]
        if missing:
            raise OCRUnavailable("TrOCR needs extra packages. Run: pip install -r requirements-trocr.txt")
        self.model_name = model_name or os.getenv("TROCR_MODEL", "microsoft/trocr-base-handwritten")
        self._model = None

    def _load(self):
        if self._model is not None:
            return
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        try:
            self._processor = TrOCRProcessor.from_pretrained(self.model_name)
            model = VisionEncoderDecoderModel.from_pretrained(self.model_name)
        except OSError as exc:
            raise OCRUnavailable(
                f"Could not load the model '{self.model_name}'. "
                "The first run needs internet to download it."
            ) from exc
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._model = model.to(self._device).eval()

    def _recognize(self, images):
        """list of black-on-white images -> list of (text, confidence 0..1)."""
        self._load()
        import torch
        from PIL import Image
        results = []
        for i in range(0, len(images), self.BATCH):
            batch = [Image.fromarray(im).convert("RGB") for im in images[i:i + self.BATCH]]
            pixels = self._processor(images=batch, return_tensors="pt").pixel_values.to(self._device)
            with torch.no_grad():
                out = self._model.generate(pixels, num_beams=3, max_new_tokens=64,
                                           output_scores=True, return_dict_in_generate=True)
            texts = self._processor.batch_decode(out.sequences, skip_special_tokens=True)
            scores = getattr(out, "sequences_scores", None)
            for j, text in enumerate(texts):
                conf = float(torch.exp(scores[j])) if scores is not None else 0.5
                results.append((text.strip(), min(1.0, max(0.0, conf))))
        return results

    def read_answers(self, pages, questions, seed=""):
        crops, n_lines = [], 0                     # crops: (line number, image)
        for page in pages:
            for line in extract_lines(page):
                crops.extend((n_lines, img) for img in line)
                n_lines += 1

        recognized = self._recognize([img for _, img in crops]) if crops else []
        per_line = {}
        for (ln, _), piece in zip(crops, recognized):
            per_line.setdefault(ln, []).append(piece)

        lines = []
        for ln in sorted(per_line):
            parts = per_line[ln]
            lines.append((" ".join(t for t, _ in parts if t), sum(c for _, c in parts) / len(parts)))

        groups = group_lines_by_marker(lines, len(questions))
        out = {}
        for q in questions:
            items = groups[q.no]
            if not items:
                out[q.no] = ("", 0.0)
                continue
            weights = [max(1, len(t)) for t, _ in items]   # long lines count for more
            conf = sum(c * w for (_, c), w in zip(items, weights)) / sum(weights)
            out[q.no] = (" ".join(t for t, _ in items), conf)
        return out


ENGINES = {"mock": MockEngine, "tesseract": TesseractEngine, "trocr": TrOCREngine}


def get_engine(name: str):
    try:
        return ENGINES[name]()
    except KeyError:
        raise ValueError(f"Unknown OCR_ENGINE '{name}'. Choose: {', '.join(ENGINES)}") from None
