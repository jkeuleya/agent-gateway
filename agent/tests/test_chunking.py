from agent.rag.chunking import Chunk, split_markdown


def test_each_heading_starts_a_chunk() -> None:
    doc = "Intro line.\n\n# Title\n\nBody.\n\n## Sub\n\nMore body.\n"

    assert split_markdown("a.md", doc) == [
        Chunk("a.md", "", "Intro line."),
        Chunk("a.md", "Title", "# Title\n\nBody."),
        Chunk("a.md", "Sub", "## Sub\n\nMore body."),
    ]


def test_heading_without_body_is_dropped() -> None:
    assert split_markdown("a.md", "# Empty\n\n# Full\n\nText.") == [
        Chunk("a.md", "Full", "# Full\n\nText.")
    ]


def test_long_section_is_cut_between_paragraphs() -> None:
    doc = "# T\n\n" + "\n\n".join(["x" * 40] * 3)

    chunks = split_markdown("a.md", doc, max_chars=90)

    assert [c.text for c in chunks] == [
        "# T\n\n" + "x" * 40 + "\n\n" + "x" * 40,
        "x" * 40,
    ]
    assert all(c.heading == "T" for c in chunks)


def test_code_fences_stay_whole() -> None:
    doc = "# T\n\n```sh\n# not a heading\n\necho hi\n```\n"

    (chunk,) = split_markdown("a.md", doc)

    assert chunk.text == "# T\n\n```sh\n# not a heading\n\necho hi\n```"
