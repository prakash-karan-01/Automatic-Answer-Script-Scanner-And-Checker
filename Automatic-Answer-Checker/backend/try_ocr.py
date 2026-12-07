"""Try the handwriting reader on ONE scan, without the web page.

  python try_ocr.py scan.jpg --lines-only --save-crops crops   # check the line cutting (no model needed)
  python try_ocr.py scan.jpg                                   # read it with TrOCR and print each line

Open the saved crops. If a crop holds two lines, or half a line, the cutting needs
tuning (see pipeline/lines.py) before any model can read it well.
"""
import argparse
from pathlib import Path

import cv2

from pipeline.lines import extract_lines
from pipeline.preprocess import load_pages, preprocess


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--lines-only", action="store_true", help="only cut lines, do not run the model")
    ap.add_argument("--save-crops", metavar="FOLDER", help="save every cropped chunk here")
    args = ap.parse_args()

    out_dir = Path(args.save_crops) if args.save_crops else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    engine = None
    if not args.lines_only:
        from pipeline.ocr import TrOCREngine
        engine = TrOCREngine()

    for p, page in enumerate(load_pages(args.path), start=1):
        lines = extract_lines(preprocess(page))
        print(f"Page {p}: found {len(lines)} line(s)")
        for ln, chunks in enumerate(lines, start=1):
            texts = engine._recognize(chunks) if engine else []
            for c, img in enumerate(chunks, start=1):
                if out_dir:
                    cv2.imwrite(str(out_dir / f"p{p}_line{ln:02d}_{c}.png"), img)
            if engine:
                text = " ".join(t for t, _ in texts)
                conf = sum(c for _, c in texts) / max(1, len(texts))
                print(f"  line {ln:02d}  [{conf:4.0%}]  {text}")
            else:
                print(f"  line {ln:02d}  {len(chunks)} chunk(s)")


if __name__ == "__main__":
    main()
