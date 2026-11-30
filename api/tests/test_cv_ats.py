from __future__ import annotations

import io

import pytest
from tests.conftest import approve, create_text, validate_schema
from fpdf import FPDF
from pypdf import PdfReader

from app.portfolio import cv_ats

# PDF mínimo sin texto extraíble: simula un CV escaneado/imagen.
SCANNED_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"

CV_LINES = [
    "Ana Dev",
    "ana@example.com",
    "Experiencia",
    "Cajera en supermercado - 2022 a 2024",
    "Atencion al cliente y cierre de caja",
    "Educación",
    "Secundario tecnico completo",
]


def _text_cv_pdf() -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", "", 11)
    for line in CV_LINES:
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _upload_cv(client, auth, data: bytes | None = None):
    resp = client.post(
        "/api/v1/session/cv",
        headers=auth,
        files={"file": ("cv.pdf", io.BytesIO(data or _text_cv_pdf()), "application/pdf")},
    )
    assert resp.status_code == 201, resp.text


def _portfolio(client, ready, achievement):
    _upload_cv(client, ready)
    resp = client.post(
        "/api/v1/portfolios/current/items",
        headers=ready,
        json={"achievement_id": achievement["id"]},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _publish(client, ready, portfolio):
    resp = client.post(
        f"/api/v1/portfolios/{portfolio['id']}/publish",
        headers=ready,
        json={"revision": portfolio["revision"], "confirm_public": True},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _pdf_text(body: bytes) -> str:
    reader = PdfReader(io.BytesIO(body))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_cv_ats_requires_session(client):
    assert client.get("/api/v1/portfolios/current/cv-ats").status_code == 401
    assert client.post("/api/v1/portfolios/current/cv-ats/approve").status_code == 401


def test_cv_ats_404_without_portfolio(client, ready):
    _upload_cv(client, ready)
    resp = client.get("/api/v1/portfolios/current/cv-ats", headers=ready)
    assert resp.status_code == 404


def test_preview_shows_cv_text_and_approved_logros(client, ready, openapi):
    ach = approve(client, ready, create_text(client, ready))
    _portfolio(client, ready, ach)

    resp = client.get("/api/v1/portfolios/current/cv-ats", headers=ready)
    assert resp.status_code == 200, resp.text
    preview = resp.json()
    validate_schema(preview, "CvAtsPreview", openapi)
    assert preview["status"] == "ready"
    assert preview["approved"] is False
    assert preview["pdf_url"] == "/api/v1/portfolios/current/cv-ats/pdf"

    titles = [s["title"] for s in preview["cv"]["sections"]]
    assert "Experiencia" in titles
    assert "Educación" in titles
    assert "Logros" in titles
    logros = preview["cv"]["sections"][titles.index("Logros")]["paragraphs"]
    assert any("App de turnos" in p for p in logros)  # título sugerido del logro

    pdf = client.get("/api/v1/portfolios/current/cv-ats/pdf", headers=ready)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    text = _pdf_text(pdf.content)
    assert "Cajera en supermercado" in text
    assert "Logros" in text


def test_public_cv_404_until_approved_then_serves_pdf(client, ready):
    ach = approve(client, ready, create_text(client, ready))
    pf = _portfolio(client, ready, ach)
    published = _publish(client, ready, pf)
    slug = published["slug"]

    # Publicado pero sin aprobación ATS: ni el endpoint ni el link existen.
    assert client.get(f"/api/v1/p/{slug}/cv").status_code == 404
    assert client.get(f"/api/v1/p/{slug}").json()["cv_url"] is None

    resp = client.post("/api/v1/portfolios/current/cv-ats/approve", headers=ready)
    assert resp.status_code == 200, resp.text
    assert resp.json()["approved"] is True
    assert resp.json()["approved_at"]

    # La aprobación habilita la descarga sin tener que republicar.
    assert client.get(f"/api/v1/p/{slug}").json()["cv_url"] == f"/api/v1/p/{slug}/cv"

    cv = client.get(f"/api/v1/p/{slug}/cv")
    assert cv.status_code == 200
    assert cv.headers["content-type"] == "application/pdf"
    assert cv.headers["content-disposition"] == f'inline; filename="cv-{slug}.pdf"'
    text = _pdf_text(cv.content)
    assert "Cajera en supermercado" in text      # texto del CV subido
    assert "App de turnos" in text              # logro aprobado, seleccionable
    assert "Educación" in text and "Experiencia" in text


def test_public_cv_404_when_download_turned_off(client, ready):
    ach = approve(client, ready, create_text(client, ready))
    pf = _portfolio(client, ready, ach)
    client.post("/api/v1/portfolios/current/cv-ats/approve", headers=ready)
    published = _publish(client, ready, pf)
    slug = published["slug"]
    assert client.get(f"/api/v1/p/{slug}/cv").status_code == 200

    # Apagar cv_downloadable retira el CV aunque la aprobación siga vigente.
    pf = client.get(f"/api/v1/portfolios/{pf['id']}", headers=ready).json()
    resp = client.patch(
        f"/api/v1/portfolios/{pf['id']}",
        headers=ready,
        json={"revision": pf["revision"], "cv_downloadable": False},
    )
    assert resp.status_code == 200
    assert client.get(f"/api/v1/p/{slug}/cv").status_code == 404
    assert client.get(f"/api/v1/p/{slug}").json()["cv_url"] is None


def test_scanned_cv_warns_and_blocks_approval(client, ready):
    ach = approve(client, ready, create_text(client, ready))
    _upload_cv(client, ready, data=SCANNED_PDF)
    resp = client.post(
        "/api/v1/portfolios/current/items",
        headers=ready,
        json={"achievement_id": ach["id"]},
    )
    assert resp.status_code == 200

    preview = client.get("/api/v1/portfolios/current/cv-ats", headers=ready).json()
    assert preview["status"] == "unreadable"
    assert preview["cv"] is None
    assert "escaneado" in preview["message"]

    resp = client.post("/api/v1/portfolios/current/cv-ats/approve", headers=ready)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "cv_ats_unavailable"

    pf = client.get("/api/v1/portfolios/current", headers=ready).json()
    published = _publish(client, ready, pf)
    assert client.get(f"/api/v1/p/{published['slug']}/cv").status_code == 404


def test_no_cv_uploaded_status(client, ready):
    ach = approve(client, ready, create_text(client, ready))
    resp = client.post(
        "/api/v1/portfolios",
        headers=ready,
        json={
            "display_name": "Ana Dev",
            "items": [{"achievement_id": ach["id"], "title": "App de turnos"}],
            "template_id": "esencial",
            "palette_id": "azul-salina",
        },
    )
    assert resp.status_code == 201, resp.text
    preview = client.get("/api/v1/portfolios/current/cv-ats", headers=ready).json()
    assert preview["status"] == "no_cv"
    assert preview["cv"] is None
    assert client.post(
        "/api/v1/portfolios/current/cv-ats/approve", headers=ready
    ).status_code == 422


def test_txt_cv_is_readable(client, ready):
    ach = approve(client, ready, create_text(client, ready))
    resp = client.post(
        "/api/v1/session/cv",
        headers=ready,
        files={"file": ("cv.txt", io.BytesIO("Ana Dev\nExperiencia\nCajera 2022".encode()), "text/plain")},
    )
    assert resp.status_code == 201, resp.text
    resp = client.post(
        "/api/v1/portfolios/current/items",
        headers=ready,
        json={"achievement_id": ach["id"]},
    )
    assert resp.status_code == 200
    preview = client.get("/api/v1/portfolios/current/cv-ats", headers=ready).json()
    assert preview["status"] == "ready"
    assert preview["cv"]["sections"][0]["title"] == "Currículum"


def test_approved_cv_stays_frozen_when_content_changes(client, ready):
    ach = approve(client, ready, create_text(client, ready))
    pf = _portfolio(client, ready, ach)
    client.post("/api/v1/portfolios/current/cv-ats/approve", headers=ready)
    published = _publish(client, ready, pf)
    slug = published["slug"]

    pf = client.get(f"/api/v1/portfolios/{pf['id']}", headers=ready).json()
    resp = client.patch(
        f"/api/v1/portfolios/{pf['id']}",
        headers=ready,
        json={"revision": pf["revision"], "display_name": "Nombre Cambiado"},
    )
    assert resp.status_code == 200

    preview = client.get("/api/v1/portfolios/current/cv-ats", headers=ready).json()
    assert preview["approved"] is True
    assert preview["stale"] is True

    # El público sigue viendo exactamente lo que la persona aprobó.
    text = _pdf_text(client.get(f"/api/v1/p/{slug}/cv").content)
    assert "Ana Dev" in text
    assert "Nombre Cambiado" not in text


def test_render_is_deterministic():
    doc = cv_ats.build_document(
        "Ana Dev", "Diseñadora", "Experiencia\nCajera - 2023",
        [{"title": "App", "occurred_on": None, "facts": ["Diseñé pantallas"]}],
    )
    assert cv_ats.render_pdf(doc) == cv_ats.render_pdf(doc)
    assert cv_ats.render_pdf(doc).startswith(b"%PDF")


@pytest.mark.parametrize("name", ["Ana ™", "Ana €", "Ana œ", "Ana — “Ux” ‰ †", "Ñandú Pérez"])
def test_render_survives_non_latin1_characters(name):
    doc = cv_ats.build_document(name, "Diseño €", "Experiencia\nCajera ™ - 2023", [])
    assert cv_ats.render_pdf(doc).startswith(b"%PDF")
