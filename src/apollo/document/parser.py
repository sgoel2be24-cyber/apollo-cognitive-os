"""Standards-aware deterministic Markdown parser with bounded Obsidian extensions."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, cast

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

from apollo.document.identifiers import stable_id
from apollo.document.models import (
    BlockType,
    Citation,
    ContentBlock,
    Frontmatter,
    Heading,
    InlineCode,
    Link,
    LinkKind,
    Note,
    ParsedNote,
    ParserFinding,
    Span,
    Tag,
)

WIKI_LINK_RE = re.compile(r"(?P<embed>!)?\[\[(?P<target>[^\]|]+)(?:\|(?P<label>[^\]]+))?\]\]")
TAG_RE = re.compile(r"(?<![\w`])#(?P<tag>[\w][\w/-]*)", re.UNICODE)
BLOCK_ID_RE = re.compile(r"(?:^|\s)\^(?P<id>[A-Za-z0-9][A-Za-z0-9_-]*)\s*$")
CALLOUT_RE = re.compile(r"^\s*>\s*\[!(?P<kind>[A-Za-z0-9_-]+)\]", re.IGNORECASE)
MATH_BLOCK_RE = re.compile(r"(?ms)^\s*\$\$\s*$.*?^\s*\$\$\s*$")
FOOTNOTE_DEFINITION_RE = re.compile(
    r"(?m)^\[\^(?P<label>[^\]]+)\]:[^\r\n]*(?:\r?\n(?: {2,}|\t)[^\r\n]*)*"
)


@dataclass(frozen=True)
class _Offsets:
    text: str
    char_lines: tuple[int, ...]

    @classmethod
    def build(cls, text: str) -> _Offsets:
        starts = [0]
        starts.extend(match.end() for match in re.finditer("\n", text))
        return cls(text=text, char_lines=tuple(starts))

    def span(self, start_line_zero: int, end_line_zero: int) -> Span:
        char_start = self.char_lines[min(start_line_zero, len(self.char_lines) - 1)]
        char_end = (
            self.char_lines[end_line_zero]
            if end_line_zero < len(self.char_lines)
            else len(self.text)
        )
        return Span(
            character_start=char_start,
            character_end=char_end,
            byte_start=len(self.text[:char_start].encode("utf-8")),
            byte_end=len(self.text[:char_end].encode("utf-8")),
            line_start=start_line_zero + 1,
            line_end=max(start_line_zero + 1, end_line_zero),
        )

    def exact_span(self, character_start: int, character_end: int) -> Span:
        start_line = self.text.count("\n", 0, character_start) + 1
        end_line = self.text.count("\n", 0, character_end) + 1
        return Span(
            character_start=character_start,
            character_end=character_end,
            byte_start=len(self.text[:character_start].encode("utf-8")),
            byte_end=len(self.text[:character_end].encode("utf-8")),
            line_start=start_line,
            line_end=end_line,
        )


class MarkdownParser:
    """Parse Markdown without writing to the source or relying solely on regexes."""

    def __init__(self) -> None:
        self._markdown = MarkdownIt("commonmark", {"html": True}).enable("table")
        self._markdown.use(footnote_plugin).use(tasklists_plugin, enabled=True)

    def parse(self, normalized_path: str, source: str) -> ParsedNote:
        path = PurePosixPath(normalized_path)
        path_text = path.as_posix()
        note_id = stable_id("note", path_text.casefold())
        offsets = _Offsets.build(source)
        source_digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        frontmatter, body_start_line, findings = self._parse_frontmatter(source, offsets)
        body = "".join(source.splitlines(keepends=True)[body_start_line:])
        tokens = self._markdown.parse(body)
        line_shift = body_start_line

        headings = self._headings(tokens, source, offsets, note_id, path_text, line_shift)
        blocks = self._blocks(tokens, source, offsets, note_id, path_text, headings, line_shift)
        links = self._links(tokens, source, offsets, note_id, blocks, line_shift)
        tags = self._tags(tokens, source, offsets, line_shift)
        inline_codes = self._inline_codes(tokens, source, offsets, line_shift)
        aliases = self._aliases(frontmatter)
        title = next((heading.text for heading in headings if heading.level == 1), path.stem)
        note_span = offsets.exact_span(0, len(source))
        note_citation = Citation(
            id=stable_id("citation", note_id, "note"),
            note_id=note_id,
            normalized_path=path_text,
            span=note_span,
        )
        note = Note(
            id=note_id,
            normalized_path=path_text,
            title=title,
            source_sha256=source_digest,
            size_bytes=len(source.encode("utf-8")),
            frontmatter=frontmatter,
            aliases=aliases,
            headings=headings,
            blocks=blocks,
            links=links,
            tags=tags,
            inline_codes=inline_codes,
            findings=findings,
            citation=note_citation,
        )
        return ParsedNote(note=note, source_text=source)

    def _parse_frontmatter(
        self, source: str, offsets: _Offsets
    ) -> tuple[Frontmatter | None, int, list[ParserFinding]]:
        if not source.startswith("---"):
            return None, 0, []
        lines = source.splitlines(keepends=True)
        closing = next(
            (index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"),
            None,
        )
        if closing is None:
            finding = ParserFinding(
                code="malformed_frontmatter",
                severity="warning",
                message="Frontmatter opening delimiter has no closing delimiter.",
                span=offsets.span(0, 1),
            )
            return Frontmatter(raw="", malformed=True, span=offsets.span(0, 1)), 0, [finding]
        raw = "".join(lines[1:closing])
        span = offsets.span(0, closing + 1)
        try:
            loaded = yaml.safe_load(raw)
            data = cast(dict[str, Any], loaded) if isinstance(loaded, dict) else {}
            malformed = loaded is not None and not isinstance(loaded, dict)
        except yaml.YAMLError:
            data = {}
            malformed = True
        findings: list[ParserFinding] = []
        if malformed:
            findings.append(
                ParserFinding(
                    code="malformed_frontmatter",
                    severity="warning",
                    message="Frontmatter could not be parsed as a mapping.",
                    span=span,
                )
            )
        return (
            Frontmatter(raw=raw, data=data, malformed=malformed, span=span),
            closing + 1,
            findings,
        )

    def _headings(
        self,
        tokens: list[Token],
        source: str,
        offsets: _Offsets,
        note_id: str,
        path: str,
        shift: int,
    ) -> list[Heading]:
        headings: list[Heading] = []
        stack: list[Heading] = []
        heading_tokens = [
            (index, token, int(token.tag[1]))
            for index, token in enumerate(tokens)
            if token.type == "heading_open" and token.map is not None
        ]
        source_line_count = len(source.splitlines())
        for heading_index, (index, token, level) in enumerate(heading_tokens):
            assert token.map is not None
            text = tokens[index + 1].content.strip() if index + 1 < len(tokens) else ""
            while stack and stack[-1].level >= level:
                stack.pop()
            heading_path = [heading.text for heading in stack] + [text]
            section_end = source_line_count
            for _next_index, next_token, next_level in heading_tokens[heading_index + 1 :]:
                if next_level <= level and next_token.map is not None:
                    section_end = next_token.map[0] + shift
                    break
            span = offsets.span(token.map[0] + shift, section_end)
            heading_id = stable_id("heading", note_id, "/".join(heading_path), str(span.line_start))
            citation = Citation(
                id=stable_id("citation", heading_id),
                note_id=note_id,
                normalized_path=path,
                heading_path=heading_path,
                span=span,
            )
            heading = Heading(
                id=heading_id,
                level=level,
                text=text,
                path=heading_path,
                parent_heading_id=stack[-1].id if stack else None,
                span=span,
                citation=citation,
            )
            headings.append(heading)
            stack.append(heading)
        return headings

    def _blocks(
        self,
        tokens: list[Token],
        source: str,
        offsets: _Offsets,
        note_id: str,
        path: str,
        headings: list[Heading],
        shift: int,
    ) -> list[ContentBlock]:
        type_map = {
            "paragraph_open": BlockType.PARAGRAPH,
            "bullet_list_open": BlockType.BULLET_LIST,
            "ordered_list_open": BlockType.NUMBERED_LIST,
            "blockquote_open": BlockType.BLOCKQUOTE,
            "fence": BlockType.CODE_FENCE,
            "code_block": BlockType.CODE_FENCE,
            "html_block": BlockType.HTML,
            "table_open": BlockType.TABLE,
            "hr": BlockType.HORIZONTAL_RULE,
            "footnote_block_open": BlockType.FOOTNOTE,
        }
        blocks: list[ContentBlock] = []
        for token in tokens:
            if token.type not in type_map or token.map is None:
                continue
            span = offsets.span(token.map[0] + shift, token.map[1] + shift)
            raw = source[span.character_start : span.character_end].rstrip("\r\n")
            block_type = type_map[token.type]
            if block_type == BlockType.BLOCKQUOTE and CALLOUT_RE.match(raw):
                block_type = BlockType.CALLOUT
            if block_type == BlockType.PARAGRAPH and MATH_BLOCK_RE.fullmatch(raw):
                block_type = BlockType.MATH
            task_match = re.match(r"^\s*[-*+]\s+\[(?P<done>[ xX])\]", raw)
            task_completed: bool | None = None
            if task_match:
                block_type = BlockType.TASK_ITEM
                task_completed = task_match.group("done").casefold() == "x"
            explicit_match = BLOCK_ID_RE.search(raw)
            explicit_id = explicit_match.group("id") if explicit_match else None
            heading = next(
                (item for item in reversed(headings) if item.span.line_start <= span.line_start),
                None,
            )
            block_id = stable_id(
                "block",
                note_id,
                str(span.line_start),
                block_type.value,
                hashlib.sha256(raw.encode()).hexdigest()[:16],
            )
            heading_path = heading.path if heading else []
            citation = Citation(
                id=stable_id("citation", block_id),
                note_id=note_id,
                normalized_path=path,
                heading_path=heading_path,
                block_id=explicit_id,
                internal_block_id=block_id,
                span=span,
            )
            blocks.append(
                ContentBlock(
                    id=block_id,
                    block_type=block_type,
                    text=raw,
                    heading_id=heading.id if heading else None,
                    heading_path=heading_path,
                    explicit_block_id=explicit_id,
                    task_completed=task_completed,
                    language=token.info.strip() or None if token.type == "fence" else None,
                    span=span,
                    citation=citation,
                )
            )
        for match in FOOTNOTE_DEFINITION_RE.finditer(source):
            span = offsets.exact_span(match.start(), match.end())
            raw = match.group(0)
            heading = next(
                (item for item in reversed(headings) if item.span.line_start <= span.line_start),
                None,
            )
            block_id = stable_id("block", note_id, "footnote", match.group("label"))
            heading_path = heading.path if heading else []
            citation = Citation(
                id=stable_id("citation", block_id),
                note_id=note_id,
                normalized_path=path,
                heading_path=heading_path,
                internal_block_id=block_id,
                span=span,
            )
            if not any(block.id == block_id for block in blocks):
                blocks.append(
                    ContentBlock(
                        id=block_id,
                        block_type=BlockType.FOOTNOTE,
                        text=raw,
                        heading_id=heading.id if heading else None,
                        heading_path=heading_path,
                        span=span,
                        citation=citation,
                    )
                )
        blocks.sort(key=lambda block: (block.span.character_start, block.id))
        return blocks

    def _links(
        self,
        tokens: list[Token],
        source: str,
        offsets: _Offsets,
        note_id: str,
        blocks: list[ContentBlock],
        shift: int,
    ) -> list[Link]:
        links: list[Link] = []
        for token in tokens:
            if token.type != "inline" or token.map is None:
                continue
            container_span = offsets.span(token.map[0] + shift, token.map[1] + shift)
            raw = source[container_span.character_start : container_span.character_end]
            source_block = next(
                (
                    block
                    for block in blocks
                    if block.span.character_start <= container_span.character_start
                    and block.span.character_end >= container_span.character_end
                ),
                None,
            )
            for match in WIKI_LINK_RE.finditer(raw):
                target_full = match.group("target").strip()
                target, fragment = self._split_fragment(target_full)
                span = offsets.exact_span(
                    container_span.character_start + match.start(),
                    container_span.character_start + match.end(),
                )
                embedded = bool(match.group("embed"))
                links.append(
                    Link(
                        id=stable_id("link", note_id, str(span.character_start), target_full),
                        kind=LinkKind.EMBED if embedded else LinkKind.WIKI,
                        source_note_id=note_id,
                        source_block_id=source_block.id if source_block else None,
                        target=target,
                        display_text=match.group("label"),
                        fragment=fragment,
                        embedded=embedded,
                        span=span,
                    )
                )
            children = token.children or []
            markdown_cursor = 0
            for child_index, child in enumerate(children):
                if child.type != "link_open":
                    continue
                href = str(child.attrGet("href") or "")
                label = (
                    str(children[child_index + 1].content)
                    if child_index + 1 < len(children)
                    else None
                )
                needle = f"[{label}]({href})" if label else href
                location = raw.find(needle, markdown_cursor)
                if location < 0:
                    location = raw.find(href, markdown_cursor)
                    needle = href
                if location < 0:
                    continue
                markdown_cursor = location + len(needle)
                span = offsets.exact_span(
                    container_span.character_start + location,
                    container_span.character_start + location + len(needle),
                )
                target, fragment = self._split_fragment(href)
                links.append(
                    Link(
                        id=stable_id("link", note_id, str(span.character_start), href),
                        kind=LinkKind.MARKDOWN,
                        source_note_id=note_id,
                        source_block_id=source_block.id if source_block else None,
                        target=target,
                        display_text=label,
                        fragment=fragment,
                        span=span,
                    )
                )
            footnote_cursor = 0
            for child in children:
                if child.type != "footnote_ref":
                    continue
                label = str(child.meta.get("label", child.meta.get("id", "")))
                needle = f"[^{label}]"
                location = raw.find(needle, footnote_cursor)
                if location < 0:
                    continue
                footnote_cursor = location + len(needle)
                span = offsets.exact_span(
                    container_span.character_start + location,
                    container_span.character_start + location + len(needle),
                )
                links.append(
                    Link(
                        id=stable_id("footnote", note_id, str(span.character_start), label),
                        kind=LinkKind.FOOTNOTE,
                        source_note_id=note_id,
                        source_block_id=source_block.id if source_block else None,
                        target=label,
                        display_text=label,
                        span=span,
                    )
                )
        unique = {link.id: link for link in links}
        return sorted(unique.values(), key=lambda link: (link.span.character_start, link.id))

    def _tags(self, tokens: list[Token], source: str, offsets: _Offsets, shift: int) -> list[Tag]:
        tags: list[Tag] = []
        seen: set[tuple[str, int]] = set()
        for token in tokens:
            if token.type != "inline" or token.map is None:
                continue
            span = offsets.span(token.map[0] + shift, token.map[1] + shift)
            raw = source[span.character_start : span.character_end]
            tag_source = re.sub(r"`[^`]*`", lambda match: " " * len(match.group(0)), raw)
            for match in TAG_RE.finditer(tag_source):
                value = match.group("tag")
                character_start = span.character_start + match.start()
                key = (value.casefold(), character_start)
                if key in seen:
                    continue
                seen.add(key)
                tag_span = offsets.exact_span(character_start, span.character_start + match.end())
                tags.append(
                    Tag(
                        id=stable_id("tag_occurrence", value.casefold(), str(character_start)),
                        value=value,
                        span=tag_span,
                    )
                )
        return tags

    def _inline_codes(
        self, tokens: list[Token], source: str, offsets: _Offsets, shift: int
    ) -> list[InlineCode]:
        results: list[InlineCode] = []
        for token in tokens:
            if token.type != "inline" or token.map is None:
                continue
            container = offsets.span(token.map[0] + shift, token.map[1] + shift)
            raw = source[container.character_start : container.character_end]
            cursor = 0
            for child in token.children or []:
                if child.type != "code_inline":
                    continue
                pattern = re.compile(r"`+\s*" + re.escape(child.content) + r"\s*`+")
                match = pattern.search(raw, cursor)
                if match is None:
                    continue
                cursor = match.end()
                span = offsets.exact_span(
                    container.character_start + match.start(),
                    container.character_start + match.end(),
                )
                results.append(
                    InlineCode(
                        id=stable_id("inline_code", str(span.character_start), child.content),
                        text=child.content,
                        span=span,
                    )
                )
        return results

    @staticmethod
    def _aliases(frontmatter: Frontmatter | None) -> list[str]:
        if frontmatter is None:
            return []
        raw: Any = frontmatter.data.get("aliases", frontmatter.data.get("alias", []))
        if isinstance(raw, str):
            return [raw]
        if isinstance(raw, list):
            return [str(item) for item in cast(list[Any], raw) if str(item).strip()]
        return []

    @staticmethod
    def _split_fragment(target: str) -> tuple[str, str | None]:
        if "#" not in target:
            return target, None
        path, fragment = target.split("#", 1)
        return path, fragment or None
