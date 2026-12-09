"""Notes as a Word document (.docx), built with the standard library only.

Takes the Markdown the Notes tab shows (headings, paragraphs, bullet and
numbered lists, tables, block quotes, **bold**, *italic*, `code`) and writes
the matching WordprocessingML, with real Word heading styles (so Word's
navigation pane and its own table of contents work), real lists and tables.
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape

ACCENT = "4F46E5"

_HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
_BULLET = re.compile(r"^(\s*)[-*•]\s+(.*)$")
_NUMBERED = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_TABLE_DIVIDER = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
# Emphasis markers touch the text they wrap (as in CommonMark), so "k * n * d"
# is multiplication, not italics, and bold text may contain a single "*".
_INLINE = re.compile(r"(\*\*(?=[^\s*])(?:[^*\n]|\*(?!\*))*?[^\s*]\*\*|`[^`]+`|\*[^*\s](?:[^*\n]*[^*\s])?\*(?!\*))")
# Characters XML 1.0 does not allow (control characters from PDF text).
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def _text(value: str) -> str:
    return escape(_INVALID_XML.sub("", value))


def _runs(text: str, bold: bool = False, italic: bool = False) -> str:
    """Inline Markdown to Word runs."""
    out = []
    for piece in _INLINE.split(text.replace("\\|", "|")):
        if not piece:
            continue
        b, i, code = bold, italic, False
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            piece, b = piece[2:-2], True
        elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            piece, code = piece[1:-1], True
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            piece, i = piece[1:-1], True
        props = ""
        if b:
            props += "<w:b/>"
        if i:
            props += "<w:i/>"
        if code:
            props += '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:shd w:val="clear" w:color="auto" w:fill="F1F1F4"/>'
        props = f"<w:rPr>{props}</w:rPr>" if props else ""
        out.append(f'<w:r>{props}<w:t xml:space="preserve">{_text(piece)}</w:t></w:r>')
    return "".join(out)


def _paragraph(runs: str, style: str | None = None, num: tuple[int, int] | None = None) -> str:
    props = ""
    if style:
        props += f'<w:pStyle w:val="{style}"/>'
    if num:
        props += f'<w:numPr><w:ilvl w:val="{num[1]}"/><w:numId w:val="{num[0]}"/></w:numPr>'
    return f"<w:p>{f'<w:pPr>{props}</w:pPr>' if props else ''}{runs}</w:p>"


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def _table(rows: list[list[str]]) -> str:
    columns = max(len(r) for r in rows)
    width = 9000 // columns
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for _ in range(columns))
    border = '<w:{0} w:val="single" w:sz="4" w:space="0" w:color="D4D4DC"/>'
    borders = "".join(border.format(side) for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
    body = []
    for r, row in enumerate(rows):
        cells = []
        for c in range(columns):
            text = row[c] if c < len(row) else ""
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="EEF0FB"/>' if r == 0 else ""
            cells.append(
                f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}</w:tcPr>'
                f'<w:p><w:pPr><w:pStyle w:val="TableText"/></w:pPr>{_runs(text, bold=(r == 0))}</w:p></w:tc>'
            )
        header = "<w:trPr><w:tblHeader/></w:trPr>" if r == 0 else ""
        body.append(f"<w:tr>{header}{''.join(cells)}</w:tr>")
    return (
        f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{borders}</w:tblBorders>'
        f'<w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
        f'<w:bottom w:w="60" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
        f"<w:tblGrid>{grid}</w:tblGrid>{''.join(body)}</w:tbl><w:p/>"
    )


def markdown_to_body(markdown: str) -> tuple[str, list[int]]:
    """(document body XML, the start number of each numbered list)."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    list_starts: list[int] = []
    current_list: str | None = None   # "ol" while inside a numbered list
    para: list[str] = []
    i = 0

    def flush():
        if para:
            out.append(_paragraph(_runs(" ".join(para))))
            para.clear()

    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            flush()
            current_list = None
            i += 1
            continue
        heading = _HEADING.match(stripped)
        if heading:
            flush()
            current_list = None
            level = len(heading.group(1))
            style = "Title" if level == 1 else f"Heading{level - 1}"
            out.append(_paragraph(_runs(heading.group(2)), style))
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and _TABLE_DIVIDER.match(lines[i + 1]):
            flush()
            rows = [_cells(stripped)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            out.append(_table(rows))
            current_list = None
            continue
        if stripped.startswith(">"):
            flush()
            current_list = None
            content = stripped.lstrip(">").strip()
            bullet = _BULLET.match(content)
            if bullet:
                out.append(_paragraph(_runs(bullet.group(2)), "QuoteList", (1, 0)))
            elif content:
                out.append(_paragraph(_runs(content), "Quote"))
            i += 1
            continue
        bullet = _BULLET.match(line)
        numbered = _NUMBERED.match(line)
        if bullet or numbered:
            flush()
            # Continuation lines (indented, not a new item) join the item with a line break.
            text = bullet.group(2) if bullet else numbered.group(3)
            extra = []
            while (i + 1 < len(lines) and re.match(r"^\s{2,}\S", lines[i + 1])
                   and not _BULLET.match(lines[i + 1]) and not _NUMBERED.match(lines[i + 1])):
                extra.append(lines[i + 1].strip())
                i += 1
            runs = _runs(text.rstrip())
            for e in extra:
                runs += "<w:r><w:br/></w:r>" + _runs(e)
            level = min(len((bullet or numbered).group(1).replace("\t", "  ")) // 2, 2)
            if bullet or level > 0:
                if level == 0:
                    current_list = "ul"
                out.append(_paragraph(runs, "ListParagraph", (1, level)))
            else:
                if current_list != "ol":
                    # A new list keeps the number it starts at ("3." after a paragraph stays 3).
                    list_starts.append(int(numbered.group(2)))
                    current_list = "ol"
                out.append(_paragraph(runs, "ListParagraph", (100 + len(list_starts), 0)))
            i += 1
            continue
        current_list = None
        para.append(stripped.rstrip("\\"))
        i += 1
    flush()
    return "".join(out), list_starts


_STYLES = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" w:eastAsia="Calibri"/>
<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="288" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:spacing w:after="240"/><w:pBdr><w:bottom w:val="single" w:sz="12" w:space="6" w:color="{ACCENT}"/></w:pBdr></w:pPr>
<w:rPr><w:b/><w:color w:val="1F1F2E"/><w:sz w:val="44"/><w:szCs w:val="44"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:pageBreakBefore w:val="0"/><w:spacing w:before="360" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr>
<w:rPr><w:b/><w:color w:val="{ACCENT}"/><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:spacing w:before="240" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr>
<w:rPr><w:b/><w:color w:val="1F1F2E"/><w:sz w:val="26"/><w:szCs w:val="26"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
<w:pPr><w:keepNext/><w:spacing w:before="200" w:after="60"/><w:outlineLvl w:val="2"/></w:pPr>
<w:rPr><w:b/><w:color w:val="44445A"/><w:sz w:val="23"/><w:szCs w:val="23"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/><w:qFormat/>
<w:pPr><w:spacing w:after="60"/><w:contextualSpacing/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/><w:qFormat/>
<w:pPr><w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="D97706"/></w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="FFF8EB"/>
<w:spacing w:before="60" w:after="60"/><w:ind w:left="240" w:right="120"/></w:pPr><w:rPr><w:color w:val="5B4A2E"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="QuoteList"><w:name w:val="Quote List"/><w:basedOn w:val="Quote"/>
<w:pPr><w:spacing w:before="0" w:after="40"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="TableText"><w:name w:val="Table Text"/><w:basedOn w:val="Normal"/>
<w:pPr><w:spacing w:after="0" w:line="252" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/>
<w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>"""


def _numbering(list_starts: list[int]) -> str:
    bullets = "".join(
        f'<w:lvl w:ilvl="{lvl}"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="{sym}"/>'
        f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{360 + 360 * lvl}" w:hanging="260"/></w:pPr>'
        f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}"/><w:color w:val="{ACCENT}"/></w:rPr></w:lvl>'
        for lvl, sym, font in ((0, "•", "Calibri"), (1, "–", "Calibri"), (2, "•", "Calibri"))
    )
    decimal = (
        '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/>'
        '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="360" w:hanging="300"/></w:pPr></w:lvl>'
    )
    nums = '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    nums += "".join(
        f'<w:num w:numId="{100 + n}"><w:abstractNumId w:val="1"/>'
        f'<w:lvlOverride w:ilvl="0"><w:startOverride w:val="{start}"/></w:lvlOverride></w:num>'
        for n, start in enumerate(list_starts, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{bullets}</w:abstractNum>'
        f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="singleLevel"/>{decimal}</w:abstractNum>'
        f"{nums}</w:numbering>"
    )


_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>"""

_ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>"""

_DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
</Relationships>"""


def to_docx(title: str, markdown: str) -> bytes:
    body, list_starts = markdown_to_body(markdown)
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}"
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/>'
        "</w:sectPr></w:body></w:document>"
    )
    core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{_text(title)}</dc:title><dc:creator>StudyGen</dc:creator></cp:coreProperties>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _ROOT_RELS)
        z.writestr("word/_rels/document.xml.rels", _DOC_RELS)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", _STYLES)
        z.writestr("word/numbering.xml", _numbering(list_starts))
        z.writestr("docProps/core.xml", core)
    return buffer.getvalue()
