"""Real PDFs printed by Qt WebEngine: one A4 page, extractable sections and live links, for every version and layout."""

from __future__ import annotations

import http.server
import threading

import pytest
from pypdf import PdfReader

from seav import engine, model, pdf_engine

pytestmark = pytest.mark.slow
CV_IDS = ("generaliste", "backend", "logiciel", "web")  # the CVs of the starter workspace


def link_targets(reader: PdfReader) -> list[str]:
    """The addresses of the clickable links of every page."""
    targets = []
    for page in reader.pages:
        for annotation in page.get("/Annots", []):
            action = annotation.get_object().get("/A")
            if action is not None and "/URI" in action:
                targets.append(str(action["/URI"]))
    return targets


@pytest.mark.parametrize("name", CV_IDS)
@pytest.mark.parametrize("layout", ("visuel", "ats"))
def test_starter_prints_to_a_single_extractable_page(renderer, workspace, name, layout):
    html_path = engine.render_profile(name, final=False, layout=layout)
    cv = model.load_cv(workspace, name)
    pdf_path = html_path.with_suffix(".pdf")

    [(ok, payload)] = renderer.print_all([(html_path, pdf_path)])
    assert ok, payload
    pages = engine.check_pdf(
        pdf_path,
        html_path.stem,
        max_pages=cv["max_pages"],
        required_sections=cv["formats"][model.LAYOUT_ALIASES[layout]]["rubriques"],
    )

    reader = PdfReader(pdf_path)
    assert pages == len(reader.pages) == 1
    assert [round(float(side)) for side in reader.pages[0].mediabox[2:]] == [595, 842]  # A4 in points
    text = reader.pages[0].extract_text()
    assert "Prénom NOM" in text
    assert "Votre ville" in text
    assert any(target.startswith("https://") for target in link_targets(reader))


def test_graphic_pdf_embeds_the_title_font(renderer, workspace):
    html_path = engine.render_profile("generaliste", layout="visuel")
    [(ok, _)] = renderer.print_all([(html_path, html_path.with_suffix(".pdf"))])
    assert ok
    fonts = {
        str(font.get_object()["/BaseFont"])
        for page in PdfReader(html_path.with_suffix(".pdf")).pages
        for font in page["/Resources"]["/Font"].values()
    }
    assert any("ChakraPetch" in name for name in fonts), fonts


def test_jobs_are_printed_in_the_order_they_were_queued(renderer, workspace):
    jobs = [(engine.render_profile(name, layout="ats"), workspace / "output" / f"ordre_{name}.pdf") for name in CV_IDS]
    answers = renderer.print_all(jobs)
    assert [payload for ok, payload in answers if ok] == [pdf for _, pdf in jobs]


def write_html(path, body, style=""):
    path.write_text(f"<!doctype html><meta charset=utf-8><style>{style}</style>{body}", encoding="utf-8")
    return path


def test_horizontal_overflow_is_refused_and_leaves_no_pdf(renderer, tmp_path):
    html = write_html(
        tmp_path / "trop-large.html",
        '<article class="page">' + "x" * 400 + "</article>",
        ".page{width:50mm;word-break:keep-all;white-space:nowrap}",
    )
    [(ok, payload)] = renderer.print_all([(html, tmp_path / "trop-large.pdf")])
    assert not ok and payload == "Débordement horizontal détecté dans le CV."
    assert not (tmp_path / "trop-large.pdf").exists()


def test_columns_cut_off_at_the_bottom_of_the_page_are_refused_and_a_fitting_page_is_not(renderer, tmp_path):
    style = ".columns{height:30mm;overflow:hidden}"
    too_long = write_html(
        tmp_path / "coupe.html",
        '<article class="page"><div class="columns"><main>' + "<p>ligne</p>" * 80 + "</main></div></article>",
        style,
    )
    fits = write_html(
        tmp_path / "tient.html",
        '<article class="page"><div class="columns"><main><p>ligne</p></main></div></article>',
        style,
    )

    answers = renderer.print_all([(too_long, tmp_path / "coupe.pdf"), (fits, tmp_path / "tient.pdf")])

    assert [ok for ok, _ in answers] == [False, True]
    assert answers[0][1] == pdf_engine.MESSAGE_CLIPPED and "coupée en bas" in answers[0][1]
    assert not (tmp_path / "coupe.pdf").exists()


def test_a_header_band_that_cuts_its_text_off_is_refused_and_a_fitting_one_is_not(renderer, tmp_path):
    style = "header{height:10mm;overflow:hidden}h1,p{margin:0;font-size:10px}.bubble{position:absolute;top:80mm}"
    cut = write_html(
        tmp_path / "entete-coupe.html",
        '<article class="page"><header><h1>Nom</h1>' + "<p>contact</p>" * 20 + "</header></article>",
        style,
    )
    fits = write_html(  # an absolutely placed decoration that sticks out is the design, not a cut
        tmp_path / "entete-tient.html",
        '<article class="page"><header><h1>Nom</h1><div class="bubble">o</div></header></article>',
        style,
    )

    answers = renderer.print_all([(cut, tmp_path / "entete-coupe.pdf"), (fits, tmp_path / "entete-tient.pdf")])

    assert [ok for ok, _ in answers] == [False, True]
    assert answers[0][1] == pdf_engine.MESSAGE_HEADER and "en-tête" in answers[0][1]
    assert not (tmp_path / "entete-coupe.pdf").exists()


def test_the_next_job_still_runs_after_a_failure(renderer, tmp_path):
    good = write_html(tmp_path / "bon.html", '<article class="page"><h1>Bonjour</h1></article>')
    answers = renderer.print_all([(tmp_path / "absent.html", tmp_path / "a.pdf"), (good, tmp_path / "b.pdf")])
    assert [ok for ok, _ in answers] == [False, True]
    assert answers[0][1] == pdf_engine.MESSAGE_LOAD
    assert "Bonjour" in PdfReader(tmp_path / "b.pdf").pages[0].extract_text()


def test_a_job_that_takes_too_long_is_stopped_with_a_clear_message(renderer, tmp_path, pump):
    good = write_html(tmp_path / "bon.html", '<article class="page"><h1>Bonjour</h1></article>')
    renderer._timeout.setInterval(1)
    [(ok, payload)] = renderer.print_all([(good, tmp_path / "lent.pdf")])
    assert not ok and payload == pdf_engine.MESSAGE_TIMEOUT
    assert "30 secondes" in payload and not (tmp_path / "lent.pdf").exists()
    renderer._timeout.setInterval(pdf_engine.TIMEOUT_MS)  # the page is rebuilt: the renderer is usable again
    [(ok, payload)] = renderer.print_all([(good, tmp_path / "rapide.pdf")])
    assert ok, payload


@pytest.mark.parametrize("settings_layer_relaxed", (False, True))
def test_a_cv_can_never_reach_the_network(renderer, tmp_path, settings_layer_relaxed):
    """Two layers refuse online content: the page settings, then the interceptor (proved alone by relaxing the first)."""
    requests: list[str] = []
    if settings_layer_relaxed:
        from PySide6.QtWebEngineCore import QWebEngineSettings

        renderer._ensure_page()
        renderer._page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server name
            requests.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        address = f"http://127.0.0.1:{server.server_port}"
        html = write_html(
            tmp_path / "reseau.html",
            f'<article class="page"><h1>Bonjour</h1><img src="{address}/pixel.png">'
            f'<link rel="stylesheet" href="{address}/style.css"></article>',
            f'.page{{background:url("{address}/fond.png")}}',
        )
        [(ok, payload)] = renderer.print_all([(html, tmp_path / "reseau.pdf")])
    finally:
        server.shutdown()
        server.server_close()
    assert ok, payload
    assert requests == []
    if settings_layer_relaxed:
        assert any("pixel.png" in blocked for blocked in renderer.blocked_requests)


def first_text_height(page) -> float:
    """Distance in points from the top edge of the page to the baseline of its first line of text."""
    found: list[float] = []

    def visit(text, cm, tm, _font, _size):
        if text.strip() and not found:
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]  # the text origin carried through the current matrix
            found.append(float(page.mediabox.top) - float(y))

    page.extract_text(visitor_text=visit)
    return found[0]


def test_page_margins_are_read_from_the_page_rule():
    assert pdf_engine.page_margins("<style>@page { size: A4; margin: 7mm 13mm; }</style>") == (7, 13, 7, 13)
    assert pdf_engine.page_margins("@page{margin:1mm 2mm 3mm 4.5mm}") == (1, 2, 3, 4.5)
    assert pdf_engine.page_margins("@page { size: A4; margin: 0; }") == (0, 0, 0, 0)
    assert pdf_engine.page_margins("@page { margin: 5mm }") == (5, 5, 5, 5)
    assert pdf_engine.page_margins("@page { margin: auto }") == (0, 0, 0, 0)
    assert pdf_engine.page_margins("<p>pas de règle</p>") == (0, 0, 0, 0)


def test_the_ats_pdf_keeps_its_page_margins_on_every_page(renderer, workspace):
    """Qt ignores the CSS @page margins: the engine passes them itself (7 mm at the top and bottom of each page)."""
    documents = engine.load_documents("generaliste")
    documents["cv"]["accroche"] = "Une phrase assez longue pour remplir la feuille. " * 200
    html = engine.render_html("generaliste", documents, layout="ats")
    html_path = workspace / "output" / "deux-pages.html"
    html_path.write_text(html, encoding="utf-8")

    [(ok, payload)] = renderer.print_all([(html_path, html_path.with_suffix(".pdf"))])

    assert ok, payload
    reader = PdfReader(html_path.with_suffix(".pdf"))
    assert len(reader.pages) >= 2
    millimetre = 72 / 25.4
    for page in reader.pages[:2]:
        assert first_text_height(page) > 6 * millimetre  # the text starts below the 7 mm margin, not at the edge


def test_the_shipped_sheets_give_the_expected_margins(workspace):
    ats = engine.render_html("generaliste", layout="ats")
    graphic = engine.render_html("generaliste", layout="visuel")
    assert pdf_engine.page_margins(ats) == (7, 13, 7, 13)
    assert pdf_engine.page_margins(graphic) == (0, 0, 0, 0)  # the graphic CV fills the whole sheet


def test_a_page_that_is_not_the_cv_is_a_load_error(renderer, tmp_path):
    """A text file shown as text (what Chromium does with a path that is too long) must not be printed as a CV."""
    html = write_html(tmp_path / "pas-un-cv.html", "<p>Profil Compétences</p>")
    [(ok, payload)] = renderer.print_all([(html, tmp_path / "pas-un-cv.pdf")])
    assert not ok and payload == pdf_engine.MESSAGE_LOAD
    assert not (tmp_path / "pas-un-cv.pdf").exists()


@pytest.mark.parametrize("settings_layer_relaxed", (False, True))
def test_a_cv_cannot_read_another_file_of_the_computer(renderer, tmp_path, settings_layer_relaxed):
    """Two layers: the page may not read local files, then the interceptor lets through the CV itself only."""
    if settings_layer_relaxed:
        from PySide6.QtWebEngineCore import QWebEngineSettings

        renderer._ensure_page()
        renderer._page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRETFILE", encoding="utf-8")
    address = secret.as_uri()
    html = write_html(
        tmp_path / "curieux.html",
        '<article class="page"><h1>Bonjour</h1><div id="out"></div>'
        f'<iframe src="{address}"></iframe></article>'
        f"<script>fetch('{address}').then(r => r.text()).then(t => out.textContent = t).catch(() => {{}})</script>",
    )
    [(ok, payload)] = renderer.print_all([(html, tmp_path / "curieux.pdf")])
    assert ok, payload
    assert "TOPSECRETFILE" not in PdfReader(tmp_path / "curieux.pdf").pages[0].extract_text()
    if settings_layer_relaxed:
        assert any("secret.txt" in blocked for blocked in renderer.blocked_requests)


def test_the_last_page_rule_wins_and_only_the_style_element_counts():
    sheet = "<style>@page { size: A4; margin: 7mm 13mm; } @page { margin: 10mm 18mm; }</style>"
    assert pdf_engine.page_margins(sheet) == (10, 18, 10, 18)
    # a text that looks like a rule in the body is not a rule
    assert pdf_engine.page_margins("<style>@page { margin: 4mm }</style><p>@page { margin: 9mm }</p>") == (4, 4, 4, 4)
