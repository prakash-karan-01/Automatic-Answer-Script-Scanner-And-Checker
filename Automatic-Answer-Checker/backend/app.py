"""Answer Checker backend.

Run:  python app.py      then open  http://localhost:5000
"""
import logging
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename

from config import Config
from pipeline import check_scripts
from pipeline.ocr import OCRUnavailable, get_engine
from pipeline.rubric import parse_rubric
from pipeline.scoring import get_similarity

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
log = logging.getLogger("answer-checker")


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def _number(form, key: str, label: str, lo: float, hi: float, integer: bool = False):
    raw = (form.get(key) or "").strip()
    try:
        value = float(raw)
    except ValueError:
        raise ApiError(f"{label} must be a number.") from None
    if not lo <= value <= hi:
        raise ApiError(f"{label} must be between {lo:g} and {hi:g}.")
    if integer:
        return int(value)
    return int(value) if value.is_integer() else value


def create_app(config=Config):
    app = Flask(__name__, static_folder=None)
    app.config.from_object(config)

    # Built once and reused, so a heavy model is only loaded one time.
    engine = get_engine(config.OCR_ENGINE)
    scorer = get_similarity(config.SIMILARITY)
    log.info("OCR engine: %s, similarity: %s", engine.name, scorer.name)

    @app.after_request
    def allow_other_origins(resp):
        # Lets the page work even when index.html is opened straight from disk.
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return resp

    @app.get("/")
    def index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.get("/<path:filename>")
    def frontend_files(filename):
        return send_from_directory(FRONTEND_DIR, filename)

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", ocr=engine.name, similarity=scorer.name)

    @app.post("/api/check")
    def check():
        uploads = [f for f in request.files.getlist("scripts") if f and f.filename]
        if not uploads:
            raise ApiError("No scripts were uploaded.")

        total = _number(request.form, "total", "Total marks", 1, 1000)
        qcount = _number(request.form, "qcount", "Number of questions", 1, 20, integer=True)
        rubric = (request.form.get("rubric") or "").strip()
        if not rubric:
            raise ApiError("The model answer is empty.")
        try:
            questions = parse_rubric(rubric, total, qcount)
        except ValueError as exc:
            raise ApiError(str(exc)) from None

        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for i, up in enumerate(uploads):
                display = Path(up.filename).name
                ext = Path(display).suffix.lower()
                if ext not in app.config["ALLOWED_EXTENSIONS"]:
                    raise ApiError(f"'{display}' is not supported. Use JPG, PNG or PDF.")
                path = Path(tmp) / f"{i}_{secure_filename(display) or 'script' + ext}"
                up.save(path)
                if path.stat().st_size > app.config["MAX_FILE_BYTES"]:
                    raise ApiError(f"'{display}' is larger than 25 MB.", 413)
                files.append((display, str(path)))

            try:
                results = check_scripts(files, questions, engine, scorer)
            except ValueError as exc:
                raise ApiError(str(exc)) from None
            except OCRUnavailable as exc:
                raise ApiError(str(exc), 501) from None

        return jsonify(results=results)

    @app.errorhandler(ApiError)
    def api_error(err):
        return jsonify(error=err.message), err.status

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="The upload is too large."), 413

    @app.errorhandler(Exception)
    def unexpected(err):
        if hasattr(err, "code") and err.code and err.code < 500:   # normal 404 etc.
            return jsonify(error=getattr(err, "description", "Request failed.")), err.code
        log.exception("Unexpected error")
        return jsonify(error="Something went wrong on the server."), 500

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        application = create_app()
    except (OCRUnavailable, ValueError) as exc:
        raise SystemExit(f"Cannot start: {exc}")
    # use_reloader=False so a big model is not loaded twice in debug mode
    application.run(debug=True, port=5000, use_reloader=False)
