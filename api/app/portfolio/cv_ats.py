from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from datetime import datetime, timezone
from xml.etree import ElementTree

from fpdf import FPDF
from pypdf import PdfReader

"""CV en formato ATS (issue #40).

Una columna, tipografía estándar, texto 100% seleccionable: sin tablas,
imágenes ni íconos que rompen los parsers de selección. El contenido sale
únicamente del CV que la persona subió (texto extraído en orden de lectura)
y de los hechos aprobados del portfolio (sección "Logros"). Nada se inventa.
"""

MIN_EXTRACTED_CHARS = 10
PREVIEW_CREATED = datetime(2026, 1, 1, tzinfo=timezone.utc)

# Títulos de sección estándar que los ATS reconocen. Se detectan dentro del
# texto extraído (la persona ya los escribió) y se re-renderizan como
# encabezados; no se agregan secciones que el CV no tenga.
KNOWN_HEADINGS = {
    "experiencia", "experiencia laboral", "experiencia profesional",
    "educacion", "educación", "formacion", "formación",
    "formacion academica", "formación académica", "estudios",
    "habilidades", "skills", "aptitudes", "competencias",
    "proyectos", "certificaciones", "certificados", "cursos",
    "idiomas", "resumen", "perfil", "perfil profesional",
    "sobre mi", "sobre mí", "objetivo", "objetivo profesional",
    "contacto", "referencias", "publicaciones", "voluntariado",
    "logros", "portfolio", "datos personales",
}

_NORMALIZED_HEADINGS = {
    unicodedata.normalize("NFKD", h).encode("ascii", "ignore").decode()
    for h in KNOWN_HEADINGS
}

_DOCX_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract_text(data: bytes, mime_type: str | None) -> str:
    """Texto del CV subido, en orden de lectura. Vacío si no se pudo leer."""
    mime = (mime_type or "").lower()
    try:
        if data[:5] == b"%PDF-" or mime == "application/pdf":
            return _extract_pdf(data)
        if data[:2] == b"PK" or "wordprocessingml.document" in mime:
            return _extract_docx(data)
        if mime in ("application/msword", "application/octet-stream"):
            return ""  # .doc binario (OLE): no se puede leer sin parser dedicado
        return _extract_txt(data)
    except Exception:
        return ""


def _extract_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _extract_docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        xml = zf.read("word/document.xml")
    paragraphs = []
    for para in ElementTree.fromstring(xml).iter(f"{_DOCX_NS}p"):
        text = "".join(node.text or "" for node in para.iter(f"{_DOCX_NS}t"))
        paragraphs.append(text)
    return "\n".join(paragraphs)


def _extract_txt(data: bytes) -> str:
    for encoding in ("utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ""


def clean_lines(raw: str) -> list[str]:
    """Normaliza el texto extraído: quita controles, espacios y líneas vacías."""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for line in raw.split("\n"):
        line = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", line).strip()
        if line:
            lines.append(line)
    return lines


def _is_heading(line: str) -> bool:
    norm = unicodedata.normalize("NFKD", line).encode("ascii", "ignore").decode()
    norm = re.sub(r"[\s:/·•\-–—]+", " ", norm).strip().lower()
    return norm in _NORMALIZED_HEADINGS


def build_document(name: str, headline: str | None, cv_text: str,
                   items: list[dict]) -> dict:
    """Documento ATS: encabezado + secciones del CV + "Logros" aprobados.

    `items` son los ítems del portfolio ya resueltos: {"title", "occurred_on",
    "facts": [textos]}. Sólo entra lo que la persona subió o aprobó.
    """
    sections = []
    lines = clean_lines(cv_text)
    current: dict | None = None
    for line in lines:
        if _is_heading(line):
            current = {"title": line.rstrip(":"), "paragraphs": []}
            sections.append(current)
        elif current is None:
            current = {"title": "Currículum", "paragraphs": [line]}
            sections.append(current)
        else:
            current["paragraphs"].append(line)

    achievements = []
    for item in items:
        title = item.get("title") or "Mi logro"
        date = item.get("occurred_on")
        achievements.append(f"{title} — {date}" if date else title)
        achievements.extend(f"- {fact}" for fact in item.get("facts") or [])
    if achievements:
        sections.append({"title": "Logros", "paragraphs": achievements})

    return {"version": 1, "name": name, "headline": headline,
            "sections": sections}


def _latin1(text: str) -> str:
    """El font core de fpdf2 sólo acepta Latin-1; reemplazos legibles para el resto."""
    text = (text.replace("•", "-").replace("·", "-")
            .replace("–", "-").replace("—", "-")
            .replace("“", '"').replace("”", '"').replace("„", '"')
            .replace("‘", "'").replace("’", "'")
            .replace("…", "..."))
    text = (text.replace("€", "EUR").replace("™", "(TM)").replace("œ", "oe")
            .replace("Œ", "OE").replace("‰", "o/oo").replace("†", "+"))
    return text.encode("latin-1", "replace").decode("latin-1")


def render_pdf(document: dict, created: datetime | None = None) -> bytes:
    """PDF de una columna, texto seleccionable; determinístico por documento."""
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=18)
    pdf.set_creation_date(created or PREVIEW_CREATED)
    pdf.add_page()

    pdf.set_font("helvetica", "B", 20)
    pdf.multi_cell(0, 9, _latin1(document["name"]), new_x="LMARGIN")
    headline = document.get("headline")
    if headline:
        pdf.set_font("helvetica", "", 12)
        pdf.multi_cell(0, 6.5, _latin1(headline), new_x="LMARGIN")

    for section in document.get("sections", []):
        pdf.ln(4)
        pdf.set_font("helvetica", "B", 13)
        pdf.multi_cell(0, 7, _latin1(section["title"]), new_x="LMARGIN")
        y = pdf.get_y() + 0.6
        pdf.set_draw_color(0, 0, 0)
        pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
        pdf.set_y(y + 2.4)
        pdf.set_font("helvetica", "", 10.5)
        for paragraph in section.get("paragraphs", []):
            pdf.multi_cell(0, 5.2, _latin1(paragraph), new_x="LMARGIN")
            pdf.ln(0.8)
    return bytes(pdf.output())
