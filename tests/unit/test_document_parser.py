from __future__ import annotations

from apollo.document.models import BlockType, LinkKind
from apollo.document.parser import MarkdownParser


def test_frontmatter_headings_aliases_blocks_links_tags_and_spans() -> None:
    source = """---
aliases: [Demo, Example]
---
# Title

## Section

Paragraph with `inline` and `#not-tag` and #topic plus [[Other Note#Part|label]]. ^proof

- [x] finished
- item

> [!NOTE] Callout
> body

```python
print("#not-a-tag")
```

[site](https://example.test/path)
"""
    parsed = MarkdownParser().parse("Folder/Note.md", source).note
    assert parsed.aliases == ["Demo", "Example"]
    assert parsed.title == "Title"
    assert [heading.path for heading in parsed.headings] == [["Title"], ["Title", "Section"]]
    assert any(block.block_type == BlockType.TASK_ITEM for block in parsed.blocks)
    assert any(block.block_type == BlockType.CALLOUT for block in parsed.blocks)
    assert any(block.block_type == BlockType.CODE_FENCE for block in parsed.blocks)
    paragraph = next(block for block in parsed.blocks if block.explicit_block_id == "proof")
    assert paragraph.citation.block_id == "proof"
    assert paragraph.citation.heading_path == ["Title", "Section"]
    assert [tag.value for tag in parsed.tags] == ["topic"]
    assert [item.text for item in parsed.inline_codes] == ["inline", "#not-tag"]
    assert {link.kind for link in parsed.links} == {LinkKind.WIKI, LinkKind.MARKDOWN}
    assert all(
        source[item.span.character_start : item.span.character_end] for item in parsed.blocks
    )


def test_malformed_frontmatter_degrades_safely() -> None:
    source = "---\naliases: [broken\n---\n# Still Parsed\n"
    note = MarkdownParser().parse("Broken.md", source).note
    assert note.frontmatter is not None and note.frontmatter.malformed
    assert note.title == "Still Parsed"
    assert [finding.code for finding in note.findings] == ["malformed_frontmatter"]


def test_identifiers_and_citations_are_stable() -> None:
    source = "# Title\n\n## Section\n\nText ^stable\n"
    parser = MarkdownParser()
    first = parser.parse("Path/Note.md", source).note
    second = parser.parse("Path/Note.md", source).note
    assert first.model_dump() == second.model_dump()
    assert first.blocks[-1].citation == second.blocks[-1].citation


def test_heading_citation_covers_complete_section_until_peer() -> None:
    source = (
        "# Root\n\n## First\n\nEvidence one.\n\n### Child\n\nNested.\n\n"
        "## Second\n\nEvidence two.\n"
    )
    note = MarkdownParser().parse("Sections.md", source).note
    first = next(heading for heading in note.headings if heading.text == "First")
    cited = source[first.span.character_start : first.span.character_end]
    assert "Evidence one." in cited
    assert "Nested." in cited
    assert "## Second" not in cited


def test_structural_types_table_html_math_horizontal_rule_and_embed() -> None:
    source = """# Types

| A | B |
| - | - |
| 1 | 2 |

---

<section>html</section>

$$
x^2
$$

![[image.png]]
"""
    note = MarkdownParser().parse("Types.md", source).note
    types = {block.block_type for block in note.blocks}
    assert {BlockType.TABLE, BlockType.HORIZONTAL_RULE, BlockType.HTML, BlockType.MATH} <= types
    assert any(link.kind == LinkKind.EMBED and link.embedded for link in note.links)


def test_footnote_reference_and_definition_are_identified() -> None:
    source = "# Notes\n\nClaim[^proof].\n\n[^proof]: Supporting evidence.\n"
    note = MarkdownParser().parse("Footnotes.md", source).note
    assert any(link.kind == LinkKind.FOOTNOTE and link.target == "proof" for link in note.links)
    assert any(block.block_type == BlockType.FOOTNOTE for block in note.blocks)


def test_repeated_identical_links_receive_distinct_source_ids() -> None:
    source = "# Links\n\n[same](Target.md) and [same](Target.md).\n"
    note = MarkdownParser().parse("Links.md", source).note
    assert len(note.links) == 2
    assert len({link.id for link in note.links}) == 2
    assert note.links[0].span.character_start < note.links[1].span.character_start


def test_overlapping_inline_token_ranges_do_not_duplicate_wikilinks() -> None:
    source = "# Links\n\n- parent [[One]]\n  - child [[Two]]\n"
    note = MarkdownParser().parse("Nested.md", source).note
    assert [(link.target, link.span.character_start) for link in note.links] == [
        ("One", source.index("[[One]]")),
        ("Two", source.index("[[Two]]")),
    ]
