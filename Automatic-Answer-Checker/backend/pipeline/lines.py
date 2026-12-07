"""Stage 2a: cut a cleaned page into lines, and each line into short chunks.

TrOCR reads ONE short line of handwriting at a time. Feed it a whole page and it
returns garbage, so we do the cutting ourselves:
  page -> lines (by finding the white gaps between them) -> chunks (a few words each).
"""
import cv2
import numpy as np

PAD = 8            # white margin kept around every crop, in pixels
MIN_LINE_PX = 12   # shorter bands are specks, not text
MAX_ASPECT = 8     # a chunk is at most this many times wider than tall


def _ink(binary: np.ndarray) -> np.ndarray:
    """White ink on black, with ruled lines and underlines removed.

    A printed rule is much thinner than a pen stroke and, near writing, it breaks into
    short pieces. So instead of looking for one long line we remove every thin
    horizontal piece that is not part of a thicker stroke."""
    ink = 255 - binary
    flat = cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, ink.shape[1] // 36), 1))
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, flat)                    # wide, flat pieces
    thick = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 1), np.uint8))    # parts at least 3 px tall
    rules = cv2.subtract(horizontal, thick)
    return cv2.subtract(ink, rules)


def _runs(mask) -> list[tuple[int, int]]:
    """Start/end of every stretch of True values."""
    runs, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(mask)))
    return runs


def _merge(runs, gap: int):
    """Join stretches that are closer together than `gap`."""
    merged = []
    for s, e in runs:
        if merged and s - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return merged


def split_lines(binary: np.ndarray) -> list[np.ndarray]:
    """Return one white-ink-on-black band per line of writing, top to bottom."""
    ink = _ink(binary)
    h, w = ink.shape
    rows = np.convolve((ink > 0).sum(axis=1).astype(float), np.ones(5) / 5, mode="same")
    if rows.max() <= 0:
        return []
    runs = _merge(_runs(rows > max(2.0, 0.04 * rows.max())), gap=max(4, int(0.006 * h)))

    bands = []
    for s, e in runs:
        if e - s < MIN_LINE_PX:
            continue
        band = ink[s:e]
        cols = np.where((band > 0).any(axis=0))[0]
        if cols.size == 0 or (band > 0).sum() < 30:
            continue
        bands.append(band[:, max(0, cols[0] - PAD):min(w, cols[-1] + 1 + PAD)])
    return bands


def chunk_line(band: np.ndarray) -> list[np.ndarray]:
    """Cut a line at the gaps between words so no piece is too wide for the model.
    Returns black-text-on-white images with a little margin."""
    h, w = band.shape
    words = _merge(_runs((band > 0).sum(axis=0) >= max(2, int(0.08 * h))), gap=max(3, int(0.35 * h)))   # ignores specks and leftover rule bits

    chunks, cur = [], None
    for s, e in words:
        if cur is None:
            cur = (s, e)
        elif e - cur[0] > MAX_ASPECT * h:
            chunks.append(cur)
            cur = (s, e)
        else:
            cur = (cur[0], e)
    if cur:
        chunks.append(cur)

    out = []
    for s, e in chunks:
        piece = band[:, max(0, s - PAD):min(w, e + PAD)]
        piece = cv2.copyMakeBorder(piece, PAD, PAD, 0, 0, cv2.BORDER_CONSTANT, value=0)
        out.append(255 - piece)
    return out


def extract_lines(binary: np.ndarray) -> list[list[np.ndarray]]:
    """Page in, list of lines out. Each line is a list of chunk images."""
    return [chunk_line(b) for b in split_lines(binary)]
