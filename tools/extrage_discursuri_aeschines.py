"""Extrage textul grecesc din cele trei discursuri TEI locale ale lui Aeschines."""

import argparse
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape


TEI_NS = "http://www.tei-c.org/ns/1.0"
NS = {"tei": TEI_NS}
SPEECH_FILES = (
    "tlg0026.tlg001.perseus-grc2.xml",
    "tlg0026.tlg002.perseus-grc2.xml",
    "tlg0026.tlg003.perseus-grc2.xml",
)


def local_name(element):
    return element.tag.rsplit("}", 1)[-1]


def text_without_notes(element):
    parts = []

    def visit(node):
        if local_name(node) == "note":
            return
        if node.text:
            parts.append(node.text)
        for child in node:
            if local_name(child) == "space":
                parts.append(" ")
            else:
                visit(child)
            if child.tail:
                parts.append(child.tail)

    visit(element)
    return " ".join("".join(parts).split())


def read_speeches(input_dir):
    speeches = []
    for filename in SPEECH_FILES:
        path = input_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Nu am găsit fișierul local: {path}")

        root = ElementTree.parse(path).getroot()
        title = root.findtext(
            ".//tei:teiHeader/tei:fileDesc/tei:titleStmt/tei:title",
            namespaces=NS,
        )
        body = root.find(".//tei:text/tei:body", NS)
        if not title or body is None:
            raise ValueError(f"Structură TEI incompletă în {path.name}")

        sections = []
        for section in body.findall('.//tei:div[@subtype="section"]', NS):
            paragraphs = [
                text_without_notes(paragraph)
                for paragraph in section.findall(".//tei:p", NS)
            ]
            paragraphs = [paragraph for paragraph in paragraphs if paragraph]
            if paragraphs:
                sections.append((section.get("n", ""), paragraphs))
        if not sections:
            raise ValueError(f"Nu am găsit secțiuni cu text în {path.name}")
        speeches.append((title, filename, sections))
    return speeches


def xml_paragraph(text, *, bold=False, size=24, page_break_before=False):
    paragraph_properties = "<w:pageBreakBefore/>" if page_break_before else ""
    return (
        f"<w:p><w:pPr>{paragraph_properties}</w:pPr><w:r>"
        f'<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" '
        f'w:eastAsia="Times New Roman" w:cs="Times New Roman"/>'
        f'{"<w:b/>" if bold else ""}<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
        f'<w:lang w:val="el-GR"/></w:rPr>'
        f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
    )


def create_document(speeches, output_path):
    paragraphs = [
        xml_paragraph("Αἰσχίνης — Οἱ λόγοι", bold=True, size=32)
    ]
    for index, (title, _filename, sections) in enumerate(speeches):
        paragraphs.append(
            xml_paragraph(title, bold=True, size=28, page_break_before=index > 0)
        )
        for section_number, section_paragraphs in sections:
            for paragraph_index, text in enumerate(section_paragraphs):
                if paragraph_index == 0 and section_number:
                    text = f"[{section_number}]  {text}"
                paragraphs.append(xml_paragraph(text))

    paragraphs.extend(
        [
            xml_paragraph("Sursă și licență", bold=True, size=24, page_break_before=True),
            xml_paragraph(
                "Text grecesc din Perseus Digital Library, The Speeches of Aeschines, "
                "ed. Charles Darwin Adams (1919). Au fost extrase textele din corpul "
                "discursurilor; notele editoriale TEI au fost omise."
            ),
            xml_paragraph(
                "Discursul 1 — https://github.com/PerseusDL/canonical-greekLit/blob/master/"
                "data/tlg0026/tlg001/tlg0026.tlg001.perseus-grc2.xml"
            ),
            xml_paragraph(
                "Discursul 2 — https://github.com/PerseusDL/canonical-greekLit/blob/master/"
                "data/tlg0026/tlg002/tlg0026.tlg002.perseus-grc2.xml"
            ),
            xml_paragraph(
                "Discursul 3 — https://github.com/PerseusDL/canonical-greekLit/blob/master/"
                "data/tlg0026/tlg003/tlg0026.tlg003.perseus-grc2.xml"
            ),
            xml_paragraph(
                "Perseus Digital Library: https://www.perseus.tufts.edu/ — licență CC BY-SA 4.0 "
                "(https://creativecommons.org/licenses/by-sa/4.0/)."
            ),
        ]
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(paragraphs)}"
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/>'
        "</w:sectPr></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    relationships = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output_path, "w", ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", content_types)
        docx.writestr("_rels/.rels", relationships)
        docx.writestr("word/document.xml", document_xml)


def main():
    project_dir = Path(__file__).resolve().parents[1]
    default_input = project_dir / "texte" / "perseus_greaca" / "Aeschines [tlg0026]"
    parser = argparse.ArgumentParser(
        description="Creează un DOCX cu textul grecesc din cele trei discursuri locale."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=default_input,
        help="dosarul cu fișierele XML TEI (implicit: dosarul local Aeschines)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=default_input.parent / "Aeschines_trei_discursuri.docx",
        help="calea fișierului Word rezultat",
    )
    args = parser.parse_args()

    speeches = read_speeches(args.input_dir)
    create_document(speeches, args.output)
    section_count = sum(len(sections) for _, _, sections in speeches)
    print(
        f"Creat: {args.output} "
        f"({len(speeches)} discursuri, {section_count} secțiuni)"
    )


if __name__ == "__main__":
    main()
