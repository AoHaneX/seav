"""A CV as a Word file (.docx), without any library and without Qt: a zip of a few XML parts.

The file is made from the same selection as the ATS page (`model.resolve_composed(profile, cv, "ats")`): one column, the
CV's own sections, order and titles, its missions and rewordings, its links as real links, no picture and no decor. It is
meant to be changed in Word or LibreOffice: titles, bullets and the contact lines use Word's own styles (Title, Heading 1,
Heading 2, List Bullet, Hyperlink), so a change of style applies to the whole page and nothing has to be rebuilt by hand.
It does not look like the graphic CV and it does not replace the PDF; a printed layout is never rebuilt from it.
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from collections.abc import Mapping, Sequence
from html import escape  # (it writes valid XML text and attribute values: &, <, >, quotes)
from pathlib import Path
from typing import Any

from . import engine, model

NAMESPACES = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)
DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
RELATIONSHIPS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEADER = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
FIRST_LINK = 100  # the ids of the links of the page (the other relationships use the first ones)
NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")  # characters a Word file cannot hold


def _text(value: Any) -> str:
    return NOT_XML.sub("", str(value or "")).strip()


def _run(text: str, *, bold: bool = False, italic: bool = False) -> str:
    properties = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "")
    return f'<w:r>{f"<w:rPr>{properties}</w:rPr>" if properties else ""}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


class _Page:
    """The paragraphs of the page and the addresses its links point to."""

    def __init__(self) -> None:
        self.body: list[str] = []
        self.links: list[str] = []

    def link(self, text: str, address: str) -> str:
        if not address:
            return _run(text)
        self.links.append(address)
        identifier = f"rId{FIRST_LINK + len(self.links) - 1}"
        return (
            f'<w:hyperlink r:id="{identifier}" w:history="1"><w:r><w:rPr><w:rStyle w:val="Hyperlink"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:hyperlink>'
        )

    def paragraph(self, *runs: str, style: str = "") -> None:
        if runs:
            properties = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
            self.body.append(f"<w:p>{properties}{''.join(runs)}</w:p>")

    def line(self, text: str, style: str = "") -> None:
        if _text(text):
            self.paragraph(_run(_text(text)), style=style)


def _address_text(address: str) -> str:
    return re.sub(r"^https?://", "", address).rstrip("/")


def _header(page: _Page, context: Mapping[str, Any]) -> None:
    page.line(context["nom"], "Title")
    page.line(context["titre"], "Subtitle")
    page.line(" · ".join(filter(None, (_text(context["localisation"]), _text(context["disponibilite"])))))
    page.line(" · ".join(filter(None, (_text(context["email"]), _text(context["telephone"])))))
    links = [(_address_text(link["url"]), link["url"]) for link in context["liens"] if _text(link["url"])]
    if _text(context["github"]):
        links.append((_address_text(context["github"]), context["github"]))
    runs: list[str] = []
    for text, address in links:
        runs += [page.link(text, address), _run("   ")]
    page.paragraph(*runs[:-1])


def _entry_title(page: _Page, first: str, second: str = "", address: str = "") -> None:
    runs = [page.link(first, address) if address else _run(first, bold=True)]
    if second:
        runs.append(_run(f" · {second}"))
    page.paragraph(*runs, style="Heading2")


def _bullets(page: _Page, item: Mapping[str, Any], names: Sequence[str]) -> None:
    """The sub-lists the CV chose (acquis, réalisations...) as bullets, one list after the other."""
    for name in names:
        for text in item[name]:
            page.line(text, "ListBullet")


def _technologies(page: _Page, item: Mapping[str, Any]) -> None:
    page.line(" · ".join(_text(text) for text in item["technologies"] if _text(text)), "Meta")


def _experiences(page: _Page, items: Sequence[Mapping[str, Any]]) -> None:
    for item in items:
        _entry_title(page, _text(item["poste"]), _text(item["entreprise"]))
        page.line(" · ".join(filter(None, (_text(item["contrat"]), _text(item["periode"])))), "Meta")
        if item["affichage"] == "missions":
            for mission in item["missions"]:
                page.line(mission, "ListBullet")
        else:
            page.line(item["description"])
        _bullets(page, item, ("realisations", "resultats"))
        _technologies(page, item)


def _projects(page: _Page, items: Sequence[Mapping[str, Any]]) -> None:
    for item in (item for item in items if item["visible"]):
        _entry_title(page, _text(item["nom"]), _text(item["type"]), _text(item["url"]))
        page.line(item["description"])
        _bullets(page, item, ("realisations", "responsabilites", "resultats"))
        page.line(item["stack"], "Meta")
        runs: list[str] = []
        for link in item["liens"]:
            text = _text(link["label"]) or _address_text(link["url"])
            runs += [page.link(text, link["url"]) if link["url"] else _run(text), _run("   ")]
        page.paragraph(*runs[:-1])


def _education(page: _Page, items: Sequence[Mapping[str, Any]]) -> None:
    for item in (item for item in items if item["visible"]):
        _entry_title(page, _text(item["titre"]))
        page.line(" · ".join(filter(None, (_text(item["organisme"]), _text(item["periode"])))), "Meta")
        page.line(item["detail"])
        _bullets(page, item, ("acquis", "competences", "travaux"))
        _technologies(page, item)


def _certifications(page: _Page, items: Sequence[Mapping[str, Any]]) -> None:
    for item in items:
        runs = [
            page.link(_text(item["titre"]), _text(item["url"]))
            if item["url"]
            else _run(_text(item["titre"]), bold=True)
        ]
        runs += [_run(f" — {_text(item['organisme'])}")] if _text(item["organisme"]) else []
        runs += [_run(f" · {_text(item['date'])}")] if _text(item["date"]) else []
        if item["competences"]:
            runs.append(_run(f" · {', '.join(_text(text) for text in item['competences'])}"))
        page.paragraph(*runs)


def _section(page: _Page, name: str, context: Mapping[str, Any]) -> None:
    if name == "profil":
        page.line(context["accroche"])
    elif name == "competences":
        for group in context["competences"]:
            elements = ", ".join(_text(element) for element in group["elements"] if _text(element))
            if elements:
                page.paragraph(
                    *([_run(f"{_text(group['titre'])} : ", bold=True)] if _text(group["titre"]) else []), _run(elements)
                )
    elif name == "experiences":
        _experiences(page, context["experiences"])
    elif name == "projets":
        _projects(page, context["projets"])
    elif name == "formation":
        _education(page, context["formations"])
    elif name == "langues":
        page.line(" · ".join(f"{_text(item['nom'])} — {_text(item['niveau'])}" for item in context["langues"]))
    elif name == "certifications":
        _certifications(page, context["certifications"])
    elif name in ("centres_interet", "competences_transversales"):
        page.line(", ".join(_text(item) for item in context[name] if _text(item)))
    elif name == "complements":
        for item in context["complements"]:
            if _text(item["titre"]):
                _entry_title(page, _text(item["titre"]))
            page.line(item["texte"])


def _style(
    identifier: str, name: str, paragraph: str = "", run: str = "", based_on: str = "Normal", kind: str = "paragraph"
) -> str:
    parent = f'<w:basedOn w:val="{based_on}"/>' if based_on else ""
    return (
        f'<w:style w:type="{kind}" w:styleId="{identifier}"><w:name w:val="{name}"/>{parent}<w:qFormat/>'
        f"{f'<w:pPr>{paragraph}</w:pPr>' if paragraph else ''}{f'<w:rPr>{run}</w:rPr>' if run else ''}</w:style>"
    )


def _size(points: float) -> str:
    return f'<w:sz w:val="{round(points * 2)}"/><w:szCs w:val="{round(points * 2)}"/>'


def _styles(language: str) -> str:
    size = _size
    return (
        f"{DECLARATION}<w:styles {NAMESPACES}><w:docDefaults><w:rPrDefault><w:rPr>"
        f'<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="Arial" w:cs="Arial"/>{size(10)}'
        f'<w:lang w:val="{language}" w:eastAsia="{language}" w:bidi="ar-SA"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
        '<w:spacing w:after="60" w:line="252" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
        + _style("Title", "Title", '<w:spacing w:after="0"/>', f"<w:b/>{size(20)}")
        + _style("Subtitle", "Subtitle", '<w:spacing w:after="80"/>', f"<w:b/>{size(13)}")
        + _style(
            "Heading1",
            "heading 1",
            '<w:keepNext/><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="555555"/></w:pBdr>'
            '<w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="0"/>',
            f"<w:b/>{size(11.5)}",
        )
        + _style(
            "Heading2",
            "heading 2",
            '<w:keepNext/><w:spacing w:before="100" w:after="0"/><w:outlineLvl w:val="1"/>',
            size(10),
        )
        + _style("Meta", "Meta", '<w:spacing w:after="30"/>', f'<w:color w:val="555555"/>{size(8.5)}')
        + _style(
            "ListBullet",
            "List Bullet",
            '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:spacing w:after="30"/>',
        )
        + _style(
            "Hyperlink",
            "Hyperlink",
            run='<w:color w:val="0563C1"/><w:u w:val="single"/>',
            based_on="",
            kind="character",
        )
        + "</w:styles>"
    )


NUMBERING = (
    f'{DECLARATION}<w:numbering {NAMESPACES}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="singleLevel"/>'
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/>'
    '<w:pPr><w:ind w:left="360" w:hanging="220"/></w:pPr></w:lvl></w:abstractNum>'
    '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
)
CONTENT_TYPES = (
    f'{DECLARATION}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/word/numbering.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    "</Types>"
)
ROOT_RELATIONSHIPS = (
    f"{DECLARATION}<Relationships {HEADER}>"
    f'<Relationship Id="rId1" Type="{RELATIONSHIPS}/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
    'Target="docProps/core.xml"/></Relationships>'
)


def _language(code: str) -> str:
    """`fr` -> `fr-FR`, `en` -> `en-US`; a code that already has a region stays."""
    known = {"fr": "fr-FR", "en": "en-US", "es": "es-ES", "de": "de-DE", "it": "it-IT", "pt": "pt-PT", "nl": "nl-NL"}
    return code if "-" in code else known.get(code.lower(), "fr-FR")


def build(context: Mapping[str, Any], language: str = "fr") -> bytes:
    """The .docx (bytes) of a composed CV (`model.resolve_composed(profile, cv, "ats")`)."""
    page = _Page()
    _header(page, context)
    for name in context["sections"]:
        before = len(page.body)
        title = _text(context["titres"].get(name)) or model.SECTION_LABELS[name]
        _section(page, name, context)
        if len(page.body) > before:  # a section with nothing to print has no title either
            page.body.insert(before, f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>{_run(title)}</w:p>')
    section = (
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1000" w:right="1134" w:bottom="1000" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>'
    )
    document = f"{DECLARATION}<w:document {NAMESPACES}><w:body>{''.join(page.body)}{section}</w:body></w:document>"
    links = "".join(
        f'<Relationship Id="rId{FIRST_LINK + index}" Type="{RELATIONSHIPS}/hyperlink" Target="{escape(address)}" TargetMode="External"/>'
        for index, address in enumerate(page.links)
    )
    relations = (
        f'{DECLARATION}<Relationships {HEADER}><Relationship Id="rId1" Type="{RELATIONSHIPS}/styles" Target="styles.xml"/>'
        f'<Relationship Id="rId2" Type="{RELATIONSHIPS}/numbering" Target="numbering.xml"/>{links}</Relationships>'
    )
    core = (
        f'{DECLARATION}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>'
        f"{escape(_text(context['nom']))} — {escape(_text(context['titre']))}</dc:title>"
        f"<dc:creator>{escape(_text(context['nom']))}</dc:creator><dc:language>{_language(language)}</dc:language>"
        "</cp:coreProperties>"
    )
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", CONTENT_TYPES)
        package.writestr("_rels/.rels", ROOT_RELATIONSHIPS)
        package.writestr("word/document.xml", document)
        package.writestr("word/_rels/document.xml.rels", relations)
        package.writestr("word/styles.xml", _styles(_language(language)))
        package.writestr("word/numbering.xml", NUMBERING)
        package.writestr("docProps/core.xml", core)
    return stream.getvalue()


def write_cv(profile: Mapping[str, Any], cv: Mapping[str, Any], folder: Path, final: bool = False) -> Path:
    """Write the Word file of a CV into `folder` (made if needed), never over an existing file: the name gets a number.
    `final` refuses (ValueError, in French) a CV that is not ready for sending, as the PDF export does."""
    profile, cv = model.normalise_profile(profile), model.normalise_cv(cv)
    missing = engine.final_blockers(profile, cv) if final else []
    if missing:
        raise ValueError("Export final bloqué :\n- " + "\n- ".join(missing))
    data = build(model.resolve_composed(profile, cv, "ats"), cv.get("langue") or "fr")
    folder.mkdir(parents=True, exist_ok=True)
    path = engine.next_available_path(folder / f"{engine.output_prefix(profile)}_{cv['id']}_Word.docx")
    temporary = path.with_name(path.name + ".pending")
    temporary.write_bytes(data)
    os.replace(temporary, path)
    return path
