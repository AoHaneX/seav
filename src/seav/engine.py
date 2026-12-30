"""Generate standalone CV HTML files and check the PDFs printed from them (no Qt here: the PDF is printed by pdf_engine)."""

import argparse
import base64
import hashlib
import os
import re
import unicodedata
from html import unescape
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from . import appearance_model, images, model, suivi
from .workspace import FONT, STYLES, TEMPLATES, default_root, ensure_workspace

ROOT = default_root()  # the user workspace; tests and the window may rebind it with set_root()
SECTION_IDS = model.SECTION_IDS
SECTION_LABELS = model.SECTION_LABELS
TEXT_SCALE_MIN = 0.75
TEXT_SCALE_MAX = 1.60
GUIDES_CSS = (  # the preview's guides: the sheet (red) and the columns (blue); outlines take no room, nothing moves
    ".page{outline:.3mm dashed #e11d48!important;outline-offset:-.3mm}"
    ".columns>main,.columns>aside,.page>main{outline:.25mm dashed #2563eb!important;outline-offset:-.25mm}"
)


def set_root(root, library_code=None):
    """Point the engine at another workspace (created and seeded if needed; an older one is converted when the
    language of its texts, `library_code`, is given: see `workspace.ensure_workspace`)."""
    global ROOT
    ROOT = ensure_workspace(Path(root), library_code=library_code)
    return ROOT


def load_yaml(path):
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def next_available_path(path):
    """Return a free path without replacing an existing file."""
    path = Path(path)
    if not path.exists():
        return path

    counter = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def validate_text_scale(scale):
    scale = float(scale)
    if not TEXT_SCALE_MIN <= scale <= TEXT_SCALE_MAX:
        raise ValueError(f"Taille globale du texte : choisir entre {TEXT_SCALE_MIN:.0%} et {TEXT_SCALE_MAX:.0%}.")
    return scale


def read_text_scale(theme, layout=None):
    """Read a layout scale and fall back to the legacy shared setting."""
    match = None
    if layout:
        match = re.search(
            rf"--text-scale-{re.escape(layout)}:\s*([0-9]+(?:\.[0-9]+)?)",
            theme,
        )
    if not match:
        match = re.search(r"--text-scale:\s*([0-9]+(?:\.[0-9]+)?)", theme)
    return validate_text_scale(match.group(1) if match else 1.0)


# The rules of the graphic page's header: a band of fixed height, which cuts its text when it grows.
HEADER_SELECTOR = re.compile(r"(?<![\w-])(?:header|h1|nav)(?![\w-])|\.(?:job|contacts)(?![\w-])")


def scale_font_sizes(css, scale, header_scale=None):
    """Scale point-based typography without changing the source stylesheets. `header_scale`: the scale of the rules
    that only draw the header (when it is not the same one: the density grows the text of the page, not the header)."""

    def sized(text, factor):
        def replace(match):
            value = float(match.group(1)) * factor
            formatted = f"{value:.3f}".rstrip("0").rstrip(".")
            return f"{formatted}pt"

        return re.sub(r"(?<![\w.-])([0-9]+(?:\.[0-9]+)?)pt\b", replace, text)

    if header_scale is None or header_scale == scale:
        return sized(css, scale)

    def rule(match):
        head = all(HEADER_SELECTOR.search(part) for part in match.group(1).split(","))
        return sized(match.group(0), header_scale if head else scale)

    return re.sub(r"([^{}@]+)\{[^{}]*\}", rule, css)


def discard(path):
    """Delete a leftover file without ever failing: one that is locked (antivirus, viewer) is only a leftover."""
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def missing_sections(text, required_sections, titles=None):
    """The headings of the required sections that do not appear in the text extracted from a PDF. `titles` are the
    custom titles of the CV ({section id: text}): the heading looked for is the one the CV prints. A line break
    inside a long heading does not matter."""
    required = [(titles or {}).get(section) or SECTION_LABELS[section] for section in required_sections]
    flat = " ".join(text.casefold().split())
    return [term for term in required if " ".join(term.casefold().split()) not in flat]


def pdf_text(pdf_path):
    """All the text of a PDF, page after page (a damaged file raises)."""
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(Path(pdf_path)).pages)


def check_pdf(pdf_path, label, max_pages=1, required_sections=(), titles=None):
    """Validate a printed PDF (page count, extractable sections); a bad PDF is deleted and explained in French."""
    from pypdf import PdfReader

    pdf_path = Path(pdf_path)
    try:
        reader = PdfReader(pdf_path)
        page_count = len(reader.pages)
        text = "\n".join(page.extract_text() or "" for page in reader.pages) if page_count <= max_pages else ""
    except Exception as error:  # noqa: BLE001 - pypdf raises many kinds of errors on a damaged file
        discard(pdf_path)
        raise ValueError(f"Le PDF créé de {label} est illisible : {error}") from error
    if page_count > max_pages:
        discard(pdf_path)
        raise ValueError(f"{label} dépasse {max_pages} page(s) A4 : raccourcir le contenu.")
    missing_terms = missing_sections(text, required_sections, titles)
    if missing_terms:
        discard(pdf_path)
        raise ValueError(
            f"Le texte du PDF n’a pas pu être extrait correctement. Rubriques absentes : {', '.join(missing_terms)}"
        )
    return page_count


def set_pdf_title(pdf_path, html_path):
    """Give the PDF what Chromium's own printout does not carry, read from its HTML page: the title (`<title>`: "name —
    job", so also the author and the subject) and the language of the document (`<html lang>`), which a screen reader
    or a PDF editor uses. Best effort, never fails: the PDF as printed stays."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, TextStringObject

    pdf_path = Path(pdf_path)
    temporary = pdf_path.with_name(pdf_path.name + ".title")
    try:
        page = Path(html_path).read_text(encoding="utf-8")
        match = re.search(r"<title>(.*?)</title>", page, re.DOTALL)
        if match is None:
            return
        title = unescape(match.group(1)).strip()
        author, _, subject = title.partition(" — ")
        writer = PdfWriter(clone_from=PdfReader(pdf_path))
        writer.add_metadata({"/Title": title, "/Author": author, "/Subject": subject} if subject else {"/Title": title})
        language = re.search(r'<html[^>]*\blang="([A-Za-z-]{2,10})"', page)
        if language:
            writer._root_object[NameObject("/Lang")] = TextStringObject(language.group(1))
        with temporary.open("wb") as stream:
            writer.write(stream)
        os.replace(temporary, pdf_path)
    except Exception:  # noqa: BLE001 - a title is a nicety: the PDF as printed stays
        discard(temporary)


def count_pdf_pages(pdf_path):
    """Number of pages of a PDF; a damaged file raises (the preview shows it, check_pdf does the deleting)."""
    from pypdf import PdfReader

    return len(PdfReader(Path(pdf_path)).pages)


_VOLATILE_PDF_FIELDS = re.compile(rb"/(?:CreationDate|ModDate)\s*\([^)]*\)|/ID\s*\[[^\]]*\]")


def pdf_signature(pdf_path):
    """A fingerprint of what a PDF draws: two prints of the same CV give the same one (the dates and the file id that
    Chromium writes into every print are left out). The preview keeps the viewer as it is when it does not change."""
    return hashlib.sha256(_VOLATILE_PDF_FIELDS.sub(b"", Path(pdf_path).read_bytes())).hexdigest()


def output_prefix(profile):
    """`CV_<first name>` for the file names, plain ASCII so that every viewer opens the files."""
    first = (profile.get("nom") or "").split()[:1]
    safe = (
        re.sub(r"[^A-Za-z0-9]+", "", unicodedata.normalize("NFKD", first[0]).encode("ascii", "ignore").decode())
        if first
        else ""
    )
    return f"CV_{safe}" if safe else "CV"


PROFILE_PAGES = {  # page of "Mon profil" (in the order of the screen) -> the profile keys it edits; the rest is "À confirmer"
    "Identité": ("nom", "localisation", "email", "telephone", "disponibilite", "photo"),
    "Liens": ("liens", "github"),
    "Expériences": ("experiences",),
    "Formations": ("formations",),
    "Compétences": ("competences",),
    "Langues": ("langues",),
    "Projets": ("projets",),
    "Certifications": ("certifications",),
    "Intérêts": ("centres_interet",),
    "Transversales": ("competences_transversales",),
    "Autres infos": ("complements",),
}


def load_documents(cv_id):
    """The documents of one CV as they are on disk: the composed profile of the CV's own library (common data and
    library, V2 shape) and the CV file, both normalised."""
    if (
        not isinstance(cv_id, str)
        or not model.CV_ID_PATTERN.fullmatch(cv_id)
        or not (ROOT / model.CVS_DIR / f"{cv_id}.yaml").is_file()
    ):
        raise ValueError("Version inconnue")
    profile, cv = model.load_cv_documents(ROOT, cv_id)
    return {"profil": profile, "cv": cv}


def unconfirmed_blockers(profile, cv):
    """One line for the items this CV prints that an assistant or an import added and nobody confirmed (or [])."""
    waiting = suivi.pending_for_cv(profile, cv)
    if not waiting:
        return []
    names = ", ".join(f"« {row['label'] or row['id']} »" for row in waiting[:5]) + (" …" if len(waiting) > 5 else "")
    return [
        f"Confirmer {len(waiting)} élément(s) ajouté(s) sans validation (à confirmer dans la bibliothèque) : {names}"
    ]


def final_blockers(profile, cv=None):
    """What stops a final export: the profile's own to-do list, missing contacts, leftover "à confirmer" marks.

    With `cv`, also the items of the library that CV prints and that nobody confirmed yet (see `suivi`).
    """
    missing = list(profile.get("a_confirmer", []))
    if not profile["email"] or not profile["telephone"]:
        missing.append("Renseigner email et telephone")
    if cv is not None:
        missing += unconfirmed_blockers(profile, cv)
    known = {key for keys in PROFILE_PAGES.values() for key in keys} | {"format_version", "suivi"}
    pages = {page: {key: profile[key] for key in keys if key in profile} for page, keys in PROFILE_PAGES.items()}
    pages["À confirmer"] = {key: value for key, value in profile.items() if key not in known}
    marked = [
        page
        for page, part in pages.items()
        if any(mark in yaml.safe_dump(part, allow_unicode=True).lower() for mark in ("à confirmer", "à compléter"))
    ]
    if marked:
        missing.append(f"Remplacer les mentions à confirmer / à compléter (à chercher dans : {', '.join(marked)})")
    return missing


def image_bytes(identifier, supplied=None):
    """The bytes of a picture of the workspace: from `supplied` (the pictures of an unsaved edit) or else from
    `images/` on the disk. A missing, linked or oversized file is a French ValueError (the CV says what is wrong)."""
    if supplied and identifier in supplied:
        return supplied[identifier]
    missing = ValueError(
        f"L’image « {identifier} » est introuvable dans le dossier images : choisissez-la de nouveau (Apparence ou "
        "Mon profil, Identité)."
    )
    try:
        path = images.path_for(ROOT, identifier)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > images.MAX_STORED_BYTES:
            raise missing
        return path.read_bytes()
    except images.ImageError as error:
        raise ValueError(str(error)) from error
    except OSError as error:
        raise missing from error


def render_html(cv_id, documents=None, theme=None, final=False, layout=None, text_scale=None, guides=False):
    """Render one CV to an HTML string. Pure: nothing is written, and `documents` is never modified.

    `documents` is `{"profil": ..., "cv": ...}` as `load_documents` returns it (a preview passes its unsaved
    edits, and may add `"images": {id: bytes}` for the pictures that are not on the disk yet); `theme` is the text of
    theme.css. Both come from the workspace on disk when they are None. The CV's own appearance (`apparence`) is
    applied on top of the theme: a CV that has none is printed exactly as before. `guides` outlines the sheet and the
    columns for the preview only (an export never asks for them).
    """
    data = documents if documents is not None else load_documents(cv_id)
    profile = model.normalise_profile(data["profil"])
    cv = model.normalise_cv(data["cv"])
    if final:
        missing = final_blockers(profile, cv)
        if missing:
            raise ValueError("Export final bloqué :\n- " + "\n- ".join(missing))
    model.validate(profile, {cv_id: cv})
    style = layout or model.default_layout(cv)
    if style not in ("visuel", "ats"):
        raise ValueError(f"Format inconnu : {style}")
    env = Environment(
        loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]), undefined=StrictUndefined
    )
    font_path = FONT
    font_face = ""
    if font_path.exists():
        font_data = base64.b64encode(font_path.read_bytes()).decode("ascii")
        font_face = (
            '@font-face{font-family:"Chakra Petch";font-style:normal;font-weight:700;'
            f'src:url("data:font/ttf;base64,{font_data}") format("truetype");}}'
        )
    if theme is None:
        theme = (ROOT / "styles/theme.css").read_text(encoding="utf-8")
    if "<" in theme:  # the theme goes into the page as it is: markup in it would run in the printed page
        raise ValueError("Le fichier styles/theme.css contient du code qui n’a rien à faire dans un thème (« < »).")
    context = model.resolve_composed(profile, cv, style)
    css = (STYLES / f"{style}.css").read_text(encoding="utf-8")
    if set(context["sections"]) & set(
        model.EXTRA_SECTION_IDS
    ):  # their styles are joined only when used (no change otherwise)
        css += (STYLES / f"{style}-rubriques.css").read_text(encoding="utf-8")
    if model.prints_sublists(context):  # the sub-lists a CV chose (acquis, réalisations...): no change otherwise
        css += (STYLES / f"{style}-details.css").read_text(encoding="utf-8")
    supplied = data.get("images")
    photo = None
    if context["photo_id"]:
        photo = {
            "src": images.data_uri(image_bytes(context["photo_id"], supplied)),
            "alt": f"Photo de {profile['nom']}",
        }
    look = appearance_model.plan(
        cv.get("apparence"),
        style,
        photo=photo is not None,
        image_uri=lambda identifier: images.data_uri(image_bytes(identifier, supplied)),
        multipage=int(context["max_pages"]) > 1,
        kicker=bool(context["surtitre"]),
    )
    if look.models_css:  # the other templates and the one-column page: joined only when chosen (no change otherwise)
        css += (STYLES / "visuel-modeles.css").read_text(encoding="utf-8")
    flux = style == "visuel" and int(context["max_pages"]) > 1  # a graphic page that may run over several sheets
    if flux:
        css += (STYLES / "visuel-flux.css").read_text(encoding="utf-8")
    if text_scale is not None:
        scale = validate_text_scale(text_scale)
    elif look.text_scale is not None:
        scale = validate_text_scale(look.text_scale)
    else:
        scale = read_text_scale(theme, style)
    # the density's text setting is on top; it grows the text of the page, never the header's (fixed height), and
    # shrinks it with the rest
    header = round(scale * min(1.0, look.text_factor), 4) if style == "visuel" else None
    css = scale_font_sizes(css, round(scale * look.text_factor, 4), header) + look.css
    if guides:
        css += GUIDES_CSS
    return env.get_template(f"{style}.html").render(
        **context,
        brouillon=not final,
        font_face=font_face,
        theme=theme,
        css=css,
        body_extra=look.body_classes + (" flux" if flux else ""),
        photo=photo,
        single_column=look.single_column,
        skills_style=look.skills_style,
        aside_sections=look.aside,
    )


def render_profile(cv_id, final=False, layout=None, output_suffix=None, text_scale=None, documents=None):
    """Render one CV to output/ and return the HTML path: from disk, or from `documents` (as `render_html` takes
    them: what the window prints is the CV as typed, saved or not)."""
    if documents is None:
        documents = load_documents(cv_id)
    html = render_html(cv_id, documents, final=final, layout=layout, text_scale=text_scale)
    style = layout or model.default_layout(documents["cv"])
    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    if output_suffix is None:
        output_suffix = "" if layout is None else f"_{style.upper()}"
    html_path = output / f"{output_prefix(documents['profil'])}_{cv_id}{output_suffix}.html"
    html_path.write_text(html, encoding="utf-8")
    return html_path


def main():
    parser = argparse.ArgumentParser(description="Génère les CV en HTML (le PDF se fabrique depuis l’application).")
    parser.add_argument(
        "--version", default=None, help="Identifiant d’un CV (dossier cvs), ou « all » (défaut : le premier)"
    )
    parser.add_argument("--final", action="store_true", help="Exiger des données confirmées")
    parser.add_argument("--also-ats", action="store_true", help="Générer aussi le format ATS")
    args = parser.parse_args()
    try:
        known = model.cv_ids(ROOT)
    except ValueError as error:
        parser.error(str(error))
    chosen = args.version or (known[0] if known else "all")
    if chosen != "all" and chosen not in known:
        parser.error(f"Version inconnue : {chosen} (choix : {', '.join((*known, 'all'))})")
    for name in known if chosen == "all" else (chosen,):
        try:
            if args.also_ats:
                html_paths = [
                    render_profile(name, args.final, layout="visuel", output_suffix="_graphique"),
                    render_profile(name, args.final, layout="ats", output_suffix="_ATS"),
                ]
            else:
                html_paths = [render_profile(name, args.final)]
        except ValueError as error:
            parser.error(str(error))
        for html_path in html_paths:
            print(f"HTML : {html_path}")


if __name__ == "__main__":
    main()
