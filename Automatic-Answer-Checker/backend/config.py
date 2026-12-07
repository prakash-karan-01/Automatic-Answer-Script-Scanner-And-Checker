"""Settings for the backend. Change them with environment variables, no code edits needed."""
import os


class Config:
    # Largest request (all scripts together) and largest single file.
    MAX_CONTENT_LENGTH = 200 * 1024 * 1024
    MAX_FILE_BYTES = 25 * 1024 * 1024

    ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}

    # Which handwriting reader to use: "mock" (demo, no install), "tesseract", or "trocr".
    # For trocr you can pick the model with TROCR_MODEL (default microsoft/trocr-base-handwritten).
    OCR_ENGINE = os.getenv("OCR_ENGINE", "mock")

    # Which similarity method to use: "auto", "tfidf" (word overlap) or "sbert" (meaning).
    # "auto" picks sbert when sentence-transformers is installed, otherwise tfidf.
    SIMILARITY = os.getenv("SIMILARITY", "auto")
