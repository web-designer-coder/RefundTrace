"""Extract page text and section-aware chunks in a bounded child process."""

import json
import re
import sys
import unicodedata
from io import BytesIO

MAX_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_PAGES = 80
MAX_PAGE_TEXT = 16_000
CHUNK_SIZE = 1200
SECTION = re.compile(r"^(?:#{1,6}\s+|(?:§\s*)?\d+(?:\.\d+)*[.):]?\s+|P-\d+\s+).+")
MODEL_CONTROL_LANGUAGE = re.compile(
    r"\b(?:system|developer)\s+(?:prompt|message|instructions?)\b|"
    r"\b(?:assistant|model)\s+(?:control|override)\b|"
    r"\b(?:ignore|override)\s+(?:the\s+|all\s+)?(?:previous|prior|system)\s+instructions?\b",
    re.IGNORECASE,
)


def model_control_language(text):
    normalized = "".join(
        char for char in unicodedata.normalize("NFKC", text) if unicodedata.category(char) != "Cf"
    )
    return bool(MODEL_CONTROL_LANGUAGE.search(" ".join(normalized.split())))


def active_content(reader):
    # The library accepts passive policy documents only. Original PDFs are never rendered in app.
    root = reader.trailer["/Root"]
    names = root.get("/Names")
    if names is not None and any(
        key in names.get_object() for key in ("/JavaScript", "/EmbeddedFiles")
    ):
        return True
    if any(k in root for k in ("/AA", "/AF", "/AcroForm")):
        return True
    open_action = root.get("/OpenAction")
    if open_action is not None:
        target = open_action.get_object()
        if hasattr(target, "get") and target.get("/S") != "/GoTo":
            return True
    for page in reader.pages:
        if "/AA" in page or "/AF" in page:
            return True
        annotations = page.get("/Annots")
        for ref in annotations.get_object() if annotations is not None else ():
            annotation = ref.get_object()
            if any(k in annotation for k in ("/AA", "/AF")) or annotation.get("/Subtype") in (
                "/FileAttachment",
                "/RichMedia",
                "/Screen",
                "/Movie",
                "/Sound",
                "/3D",
                "/Widget",
            ):
                return True
            action = annotation.get("/A")
            if action is not None and action.get_object().get("/S") not in ("/URI", "/GoTo"):
                return True
    return False


def heading_for(line):
    if not 3 <= len(line) <= 100 or line.endswith((".", "?", "!")):
        return None
    if SECTION.fullmatch(line) or (line.isupper() and any(c.isalpha() for c in line)):
        return line.lstrip("# ").strip()
    return None


def chunk_text(text, heading):
    chunks = []
    paragraph = []

    def flush():
        remaining = "\n".join(paragraph).strip()
        while remaining:
            end = len(remaining)
            if end > CHUNK_SIZE:
                end = max(
                    remaining.rfind(" ", 0, CHUNK_SIZE + 1),
                    remaining.rfind("\n", 0, CHUNK_SIZE + 1),
                )
                if end < CHUNK_SIZE // 2:
                    end = CHUNK_SIZE
            chunks.append({"heading": heading, "body": remaining[:end].rstrip()})
            remaining = remaining[end:].lstrip()
        paragraph.clear()

    for line in text.splitlines():
        label = heading_for(line)
        if label:
            flush()
            heading = label
            paragraph.append(line)
        else:
            paragraph.append(line)
    flush()
    return chunks, heading


def parse_pdf(payload):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if len(payload) > MAX_UPLOAD_BYTES or not payload.startswith(b"%PDF-"):
        return {"error": "Choose a valid PDF within the upload limit."}
    try:
        reader = PdfReader(BytesIO(payload), strict=False)
        if reader.is_encrypted:
            return {"error": "Password-protected PDFs are unsupported. Upload an unlocked copy."}
        count = len(reader.pages)
        if not 1 <= count <= MAX_PAGES:
            return {"error": f"Policy PDFs must contain 1 to {MAX_PAGES} pages."}
        if active_content(reader):
            return {
                "error": "Upload a passive PDF without forms, attachments or active content.",
                "security_reason": "active_pdf_content",
            }
        pages = []
        flagged = []
        heading = None
        for number, page in enumerate(reader.pages, 1):
            try:
                lines = (page.extract_text() or "").splitlines()
            except (PdfReadError, ValueError, NotImplementedError):
                lines = []
            text = "\n".join(" ".join(line.replace("\x00", "").split()) for line in lines).strip()
            if model_control_language(text):
                flagged.append(number)
            readable = 12 <= sum(char.isalnum() for char in text) and len(text) <= MAX_PAGE_TEXT
            chunks, heading = chunk_text(text, heading) if readable else ([], heading)
            pages.append(
                {
                    "page_number": number,
                    "extracted_text": text[:MAX_PAGE_TEXT],
                    "readable": readable,
                    "chunks": chunks,
                }
            )
        return {
            "pages": pages,
            "security_pages": flagged,
            "security_reason": "model_control_language" if flagged else None,
        }
    except (
        PdfReadError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        RecursionError,
        NotImplementedError,
    ):
        return {"error": "The PDF could not be read. Export a fresh searchable copy."}


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource

        # The release runs this parser as a non-root child with a separate memory limit.
        ceiling = 256 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (ceiling, ceiling))
    payload = sys.stdin.buffer.read(MAX_UPLOAD_BYTES + 1)
    sys.stdout.buffer.write(json.dumps(parse_pdf(payload), ensure_ascii=False).encode("utf-8"))
