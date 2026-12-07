# Answer Checker: backend

Flask API that runs the checking pipeline. It also serves the frontend, so one command runs everything.

## Run it

```bash
cd backend
python -m venv venv
venv\Scripts\activate          # Windows   (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
python app.py
```

Open **http://localhost:5000**, upload any JPG, PNG or PDF, add a model answer, and press Start checking.
Run the tests with `python -m unittest discover tests -v`.

## Folder map

| File | Job |
|---|---|
| `app.py` | The web server: `GET /api/health`, `POST /api/check`, serves the frontend |
| `config.py` | Settings (OCR engine, similarity method, size limits) |
| `pipeline/rubric.py` | Turns the model-answer text into questions and marks |
| `pipeline/preprocess.py` | Stage 1: grayscale, denoise, black-and-white, straighten (OpenCV) |
| `pipeline/lines.py` | Stage 2a: cuts a page into lines and short chunks (TrOCR reads one short line at a time) |
| `pipeline/segment.py` | Stage 2b: groups lines into answers using Q1, Q2 ... markers |
| `pipeline/ocr.py` | Stage 3: reads handwriting. Engines: `mock`, `tesseract`, `trocr` |
| `pipeline/clean.py` | Stage 4: tidies the text |
| `pipeline/scoring.py` | Stages 5 and 6: similarity, marks, confidence |
| `pipeline/__init__.py` | Runs all stages for every script |

## Switching on the real parts

Settings are environment variables.

- Real OCR (neat or printed writing): install the Tesseract program, `pip install pytesseract`, then `OCR_ENGINE=tesseract`.
- Real semantic scoring: `pip install sentence-transformers`. It is picked automatically (`SIMILARITY=auto`), or force it with `SIMILARITY=sbert`.

On Windows, set a variable with `set OCR_ENGINE=tesseract` before `python app.py`.

## Using TrOCR (handwriting model)

```bash
pip install -r requirements-trocr.txt
set OCR_ENGINE=trocr            # Mac/Linux: export OCR_ENGINE=trocr
python app.py
```

- The model is downloaded on the first request (internet needed once). `microsoft/trocr-base-handwritten` is about 1.3 GB; for a slower laptop use `TROCR_MODEL=microsoft/trocr-small-handwritten`.
- It reads English handwriting only, one short line at a time. Students must start each answer with `Q1`, `Q2` ... so answers can be told apart. Text before the first marker (name, roll number) is ignored.
- On CPU expect a few seconds per line, so a page can take about a minute. A GPU is used automatically if you have one.
- Test on one scan first, without the web page:
  `python try_ocr.py scan.jpg --lines-only --save-crops crops` shows how the page is cut into lines (open the `crops` folder and check each picture), then `python try_ocr.py scan.jpg` prints what the model reads for each line.

## What is real and what is a placeholder

- Real: file handling, preprocessing, rubric parsing, text cleaning, marks mapping, the API, error messages.
- Placeholder: the `mock` OCR engine does not read the image. It builds a student answer from the model answer so the whole flow can be tested.
- Needs your data: the similarity thresholds in `scoring.py` and the `confidence()` formula are starting values. Tune them on real scripts with teacher-marked answers.
