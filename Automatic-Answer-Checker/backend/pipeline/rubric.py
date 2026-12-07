"""Stage 0: turn the teacher's model-answer text into a list of questions with marks."""
import re
from dataclasses import dataclass

MARKS_RE = re.compile(r"\(\s*(\d+(?:\.\d+)?)\s*marks?\s*\)\s*$", re.I)
PREFIX_RE = re.compile(r"^\s*(?:q(?:uestion)?\s*)?\d+\s*[:.)\-]\s*", re.I)


@dataclass
class Question:
    no: int
    max: float
    expected: str


def _num(x: float):
    return int(x) if float(x).is_integer() else x


def parse_rubric(text: str, total: float, qcount: int) -> list[Question]:
    """One non-empty line per question, e.g. 'Q1: Defines a stack (10 marks)'.

    - If every line ends with '(N marks)', those marks are used and must add up to `total`.
    - Otherwise the total is shared equally; the last question takes the remainder
      (same rule the frontend demo uses).
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) != qcount:
        raise ValueError(
            f"The model answer has {len(lines)} line(s) but you set {qcount} question(s). "
            "Write exactly one line per question."
        )

    given, expected = [], []
    for ln in lines:
        m = MARKS_RE.search(ln)
        given.append(float(m.group(1)) if m else None)
        body = MARKS_RE.sub("", ln)
        expected.append(PREFIX_RE.sub("", body).strip())

    if all(g is not None for g in given):
        if abs(sum(given) - total) > 1e-6:
            raise ValueError(
                f"The marks in the model answer add up to {_num(sum(given))}, "
                f"but total marks is {_num(total)}."
            )
        marks = given
    else:
        base = int(total // qcount)
        marks = [base] * (qcount - 1) + [total - base * (qcount - 1)]

    return [Question(i + 1, _num(m), e) for i, (m, e) in enumerate(zip(marks, expected))]
