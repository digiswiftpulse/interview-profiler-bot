import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_resume_text(file_path: str, max_chars: int = 18000) -> str:
    """
    Extracts plain text from a candidate's CV/Resume (.pdf, .docx, or .txt/.md)
    for cross-checking against the interview transcript and JD.
    """
    path = Path(file_path)
    if not path.exists():
        return ""

    suffix = path.suffix.lower()
    text = ""

    try:
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n".join(pages)
        elif suffix == ".docx":
            from docx import Document

            doc = Document(str(path))
            parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                    if row_text:
                        parts.append(row_text)
            text = "\n".join(parts)
        else:
            text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception as exc:
        logger.warning("Failed to parse resume %s: %s", path.name, exc)
        return ""

    cleaned = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    return cleaned[:max_chars]
