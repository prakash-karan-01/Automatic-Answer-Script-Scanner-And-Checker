"""Stage 2: split the text of a script into answers, one per question."""
import re

# Matches lines that start with "Q1", "Q.2", "Question 3", "Ans 4", "Answer 5:" ...
MARKER_RE = re.compile(r"^\s*(?:q(?:uestion)?|ans(?:wer)?)\s*[.\-:]?\s*(\d{1,2})\b[.):\-]?", re.I | re.M)


def split_by_markers(text: str, qcount: int) -> dict[int, str]:
    """Return {question number: answer text}. Questions with no marker get ''."""
    answers = {n: "" for n in range(1, qcount + 1)}
    matches = list(MARKER_RE.finditer(text))
    for i, m in enumerate(matches):
        no = int(m.group(1))
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        if no in answers:
            piece = text[m.end():end].strip()
            answers[no] = (answers[no] + " " + piece).strip()
    return answers


def group_lines_by_marker(lines, qcount: int) -> dict[int, list[tuple[str, float]]]:
    """lines: [(text, confidence), ...] in reading order.
    Starts a new answer whenever a line begins with Q1, Q2 ... and returns
    {question number: [(text, confidence), ...]}. Lines before the first marker
    (name, roll number, headings) are ignored."""
    groups = {n: [] for n in range(1, qcount + 1)}
    current = None
    for text, conf in lines:
        m = MARKER_RE.match(text)
        if m:
            current = int(m.group(1))
            text = text[m.end():].strip()
        if current in groups and text:
            groups[current].append((text, conf))
    return groups
