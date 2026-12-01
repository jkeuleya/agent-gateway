"""Split Markdown documents into chunks small enough to embed and cite.

Each heading starts a new chunk. A section longer than `max_chars` is cut
between paragraphs. Lines inside code fences are never treated as headings
or paragraph breaks, so code blocks stay whole.
"""

from dataclasses import dataclass

MAX_CHARS = 1500


@dataclass(frozen=True)
class Chunk:
    """A piece of a document, with where it comes from."""

    source: str  # file path, e.g. "docs/architecture.md"
    heading: str  # title of the section it belongs to ("" before any heading)
    text: str


def split_markdown(source: str, markdown: str, max_chars: int = MAX_CHARS) -> list[Chunk]:
    chunks: list[Chunk] = []
    for heading, paragraphs in _sections(markdown):
        for text in _pack(paragraphs, max_chars):
            chunks.append(Chunk(source, heading, text))
    return chunks


def _sections(markdown: str) -> list[tuple[str, list[str]]]:
    """(heading, paragraphs) pairs, in document order."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    paragraph: list[str] = []
    in_fence = False

    def end_paragraph() -> None:
        if paragraph:
            sections[-1][1].append("\n".join(paragraph))
            paragraph.clear()

    for line in markdown.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith("#"):
            end_paragraph()
            sections.append((line.lstrip("#").strip(), []))
            paragraph.append(line)  # the chunk keeps its heading line
        elif not in_fence and not line.strip():
            end_paragraph()
        else:
            paragraph.append(line)
    end_paragraph()
    # Drop sections that hold nothing beyond their own heading line.
    return [(h, p) for h, p in sections if p and not (len(p) == 1 and p[0].startswith("#"))]


def _pack(paragraphs: list[str], max_chars: int) -> list[str]:
    """Group paragraphs into texts of at most `max_chars` when possible.

    A single paragraph longer than the limit stays whole.
    """
    texts: list[str] = []
    current = ""
    for paragraph in paragraphs:
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if current and len(candidate) > max_chars:
            texts.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        texts.append(current)
    return texts
