from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from math import ceil
from pathlib import PurePosixPath
import re
import unicodedata
from zipfile import ZipFile

from docx import Document
from docx.table import Table
from pypdf import PdfReader
from .config import digest


@dataclass
class Block:
    start: int
    end: int
    page: int | None
    heading: str
    skip: bool = False


@dataclass
class DocumentText:
    source: str
    blocks: list[Block]
    pages: int | None


@dataclass
class Passage:
    id: str
    doc_id: str
    name: str
    page: int | None
    heading: str
    position: int
    start: int
    end: int
    original: str
    text: str
    tokens: int
    content_hash: str
    embedding_key: str
    offsets: list

    def citation(self):
        label = self.name
        if self.page:
            label += f" · p. {self.page}"
        if self.heading:
            label += " · " + self.heading
        return f"{label} · chars {self.start}–{self.end}"

    def source_span(self, start, end):
        if not 0 <= start < end <= len(self.offsets):
            raise ValueError("Invalid evidence offsets.")
        return self.start + self.offsets[start][0], self.start + self.offsets[end - 1][
            1
        ]


def filename(name):
    name = PurePosixPath(str(name).replace("\\", "/")).name
    if name in {"", ".", ".."} or not name.isprintable() or len(name) > 200:
        raise ValueError("Invalid filename.")
    return name


def parse(name, data, limit):
    if not data or len(data) > limit:
        raise ValueError("Empty upload or configured size limit exceeded.")
    ext = PurePosixPath(filename(name)).suffix.lower()
    segments = []
    pages = None
    heads = {}

    def heading(level, text):
        for k in list(heads):
            if k >= level:
                del heads[k]
        heads[level] = text.strip()

    try:
        if ext in {".txt", ".md", ".markdown"}:
            source = data.decode("utf-8-sig")
            if "\x00" in source or source.startswith(("%PDF-", "PK\x03\x04")):
                raise ValueError("Expected UTF-8 text.")
            for part in (
                re.split(r"(?m)(?=^#{1,6}[ \t]+)", source)
                if ext != ".txt"
                else [source]
            ):
                m = (
                    re.match(r"^(#{1,6})[ \t]+([^\r\n]+)", part)
                    if ext != ".txt"
                    else None
                )
                if m:
                    heading(len(m[1]), m[2])
                segments.append((part, None, " / ".join(heads.values()), False))
        elif ext == ".docx":
            with ZipFile(BytesIO(data)) as archive:
                if (
                    "word/document.xml" not in archive.namelist()
                    or len(archive.infolist()) > 4096
                    or sum(i.file_size for i in archive.infolist()) > 64 * 1024**2
                ):
                    raise ValueError("Invalid or oversized DOCX package.")
            for p in Document(BytesIO(data)).iter_inner_content():
                if isinstance(p, Table):
                    text = "\n".join(
                        " | ".join(c.text for c in row.cells) for row in p.rows
                    )
                else:
                    text = p.text
                    style = p.style.name if p.style else ""
                    m = re.fullmatch(r"Heading (\d)", style)
                    if m:
                        heading(int(m[1]), text)
                    if style.startswith("List Bullet"):
                        text = "• " + text
                segments.append((text, None, " / ".join(heads.values()), False))
        elif ext == ".pdf":
            if b"%PDF-" not in data[:1024]:
                raise ValueError("Invalid PDF signature.")
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted:
                raise ValueError("Password-protected PDF. Use a decrypted copy.")
            pages = len(reader.pages)
            if pages > 200:
                raise ValueError("Split PDFs longer than 200 pages.")
            extracted = []
            first = Counter()
            last = Counter()
            total = 0
            for page in reader.pages:
                text = page.extract_text() or ""
                total += len(text)
                if total > 3_000_000:
                    raise ValueError("Extracted text is too long.")
                lines = [s.strip() for s in text.splitlines() if s.strip()]
                if len(lines) >= 4:
                    first[lines[0]] += 1
                    last[lines[-1]] += 1
                extracted.append((text, lines))
            for page, (text, lines) in enumerate(extracted, 1):
                left = 0
                right = len(text)
                if pages >= 3 and len(lines) >= 4:
                    if first[lines[0]] >= ceil(0.8 * pages):
                        left = text.index(lines[0]) + len(lines[0])
                        segments.append((text[:left], page, "", True))
                    if last[lines[-1]] >= ceil(0.8 * pages):
                        right = text.rindex(lines[-1])
                segments.append((text[left:right], page, "", False))
                if right < len(text):
                    segments.append((text[right:], page, "", True))
            if not any(text.strip() and not skip for text, _, _, skip in segments):
                raise ValueError("PDF has no extractable text. OCR is unavailable.")
        else:
            raise ValueError("Choose PDF, DOCX, TXT or Markdown.")
    except UnicodeDecodeError as exc:
        raise ValueError("Save the text as UTF-8.") from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Cannot parse the uploaded file; it may be corrupt.") from exc
    blocks = []
    pieces = []
    offset = 0
    for i, (text, page, section, skip) in enumerate(segments):
        if i and (ext == ".docx" or ext == ".pdf" and page != blocks[-1].page):
            pieces.append("\n\n")
            offset += 2
        blocks.append(Block(offset, offset + len(text), page, section, skip))
        pieces.append(text)
        offset += len(text)
    source = "".join(pieces)
    if not source.strip() or len(source) > 3_000_000:
        raise ValueError("Empty or excessively long extracted text.")
    return DocumentText(source, blocks, pages)


def normalized(raw, pdf):
    chars = []
    ranges = []
    for m in re.finditer(r"\s+|[^\s][\u0300-\u036f]*", raw):
        value = m.group()
        if value.isspace():
            lf = value.replace("\r\n", "\n").replace("\r", "\n").count("\n")
            is_list = re.match(r"(?:[•*-]|\d+[.)])\s", raw[m.end() : m.end() + 12])
            value = "\n\n" if lf >= 2 else "\n" if lf and (not pdf or is_list) else " "
        else:
            value = unicodedata.normalize("NFC", value)
        chars.append(value)
        ranges.extend([m.span()] * len(value))
    return "".join(chars), ranges


def chunk(parsed, doc_id, name, cfg, models):
    tok = models.graph("encoder").tokenizer
    sig = cfg.signature(models)
    model_key = cfg.model_key(models)
    groups = []
    for b in parsed.blocks:
        if b.skip or not parsed.source[b.start : b.end].strip():
            continue
        if (
            groups
            and groups[-1][:2] == [b.page, b.heading]
            and not parsed.source[groups[-1][3] : b.start].strip()
        ):
            groups[-1][3] = b.end
        else:
            groups.append([b.page, b.heading, b.start, b.end])
    out = []
    for page, section, base, end in groups:
        raw = parsed.source[base:end]
        text, ranges = normalized(raw, page is not None)
        offsets = tok.encode(text, add_special_tokens=False).offsets
        breaks = {
            m.end() for m in re.finditer(r"[.!?](?=\s|$)|\n(?=\n)|\n(?=[•*\-])", text)
        }
        i = 0
        while i < len(offsets):
            j = min(i + cfg.tokens, len(offsets))
            if cfg.strategy == "structure" and j < len(offsets):
                options = [
                    k
                    for k in range(i + max(1, (j - i) // 2), j + 1)
                    if any(
                        p in breaks for p in range(offsets[k - 1][1], offsets[k][0] + 1)
                    )
                ]
                if options:
                    j = options[-1]
            a = offsets[i][0]
            while j > i:
                b = offsets[j - 1][1]
                value = text[a:b]
                count = len(tok.encode(value, add_special_tokens=False).ids)
                if count <= cfg.tokens and len(value) <= 5000:
                    break
                j -= 1
            if j <= i:
                raise ValueError("One token exceeds the supported passage size.")
            left = ranges[a][0]
            right = ranges[b - 1][1]
            sha = digest(value)
            key = "C-" + digest(f"{doc_id}/{sig}/{base + left}/{base + right}")[:24]
            out.append(
                Passage(
                    key,
                    doc_id,
                    name,
                    page,
                    section,
                    len(out) + 1,
                    base + left,
                    base + right,
                    raw[left:right],
                    value,
                    count,
                    sha,
                    digest(model_key + sha),
                    [(x - left, y - left) for x, y in ranges[a:b]],
                )
            )
            if len(out) > 5000:
                raise ValueError(
                    "Too many chunks. Increase chunk size or split the file."
                )
            if j == len(offsets):
                break
            i = max(i + 1, j - cfg.overlap)
    if not out:
        raise ValueError("No indexable text.")
    return out
