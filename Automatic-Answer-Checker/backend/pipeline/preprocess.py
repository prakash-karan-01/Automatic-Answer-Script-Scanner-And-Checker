"""Stage 1: load a scan and clean it up (grayscale, denoise, black-and-white, straighten)."""
from pathlib import Path

import cv2
import numpy as np

MAX_SIDE = 2000   # larger scans are shrunk so processing stays fast


def load_pages(path: str) -> list[np.ndarray]:
    """Return every page of the file as a BGR image."""
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        return _load_pdf(path)
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Could not read '{Path(path).name}'. Is it a valid JPG or PNG?")
    return [img]


def _load_pdf(path: str) -> list[np.ndarray]:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise ValueError("PDF scans need PyMuPDF. Run: pip install pymupdf") from exc
    pages = []
    with fitz.open(path) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            if pix.n == 1:
                arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
            elif pix.n == 4:
                arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
            else:
                arr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            pages.append(arr)
    if not pages:
        raise ValueError(f"'{Path(path).name}' has no pages.")
    return pages


def estimate_skew(ink: np.ndarray, limit: float = 10.0, step: float = 0.5) -> float:
    """Find the tilt (degrees) by trying small rotations and keeping the one where
    text lines are sharpest. `ink` is white text on black."""
    scale = 600 / max(ink.shape)
    small = cv2.resize(ink, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else ink
    h, w = small.shape
    best_angle, best_score = 0.0, -1.0
    for angle in np.arange(-limit, limit + step, step):
        m = cv2.getRotationMatrix2D((w / 2, h / 2), float(angle), 1.0)
        rotated = cv2.warpAffine(small, m, (w, h), flags=cv2.INTER_NEAREST)
        score = float(np.var(rotated.sum(axis=1, dtype=np.float64)))
        if score > best_score:
            best_angle, best_score = float(angle), score
    return best_angle


def preprocess(img: np.ndarray) -> np.ndarray:
    """BGR image in, clean black-text-on-white image out."""
    h, w = img.shape[:2]
    if max(h, w) > MAX_SIDE:
        s = MAX_SIDE / max(h, w)
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.fastNlMeansDenoising(gray, None, h=10)
    # Adaptive threshold copes with shadows and uneven lighting from phone scans.
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, 31, 15)

    angle = estimate_skew(255 - binary)
    if abs(angle) >= 0.5:
        h, w = binary.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        binary = cv2.warpAffine(binary, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
        binary = cv2.threshold(binary, 127, 255, cv2.THRESH_BINARY)[1]   # rotation blurs edges; sharpen again
    return binary
