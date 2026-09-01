"""Typed canonical Markdown document model for Phase 1."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DOCUMENT_SCHEMA_VERSION = "1.0"


class DocumentModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    schema_version: Literal["1.0"] = DOCUMENT_SCHEMA_VERSION


class Span(DocumentModel):
    character_start: int = Field(ge=0)
    character_end: int = Field(ge=0)
    byte_start: int = Field(ge=0)
    byte_end: int = Field(ge=0)
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)

    @model_validator(mode="after")
    def ordered(self) -> Span:
        if self.character_end < self.character_start or self.byte_end < self.byte_start:
            raise ValueError("span end must not precede span start")
        if self.line_end < self.line_start:
            raise ValueError("line end must not precede line start")
        return self


class Frontmatter(DocumentModel):
    raw: str
    data: dict[str, Any] = Field(default_factory=dict)
    malformed: bool = False
    span: Span | None = None


class BlockType(StrEnum):
    PARAGRAPH = "paragraph"
    BULLET_LIST = "bullet_list"
    NUMBERED_LIST = "numbered_list"
    TASK_ITEM = "task_item"
    BLOCKQUOTE = "blockquote"
    CODE_FENCE = "code_fence"
    HTML = "html"
    TABLE = "table"
    HORIZONTAL_RULE = "horizontal_rule"
    MATH = "math"
    CALLOUT = "callout"
    FOOTNOTE = "footnote"
    OTHER = "other"


class LinkKind(StrEnum):
    MARKDOWN = "markdown"
    WIKI = "wiki"
    EMBED = "embed"
    FOOTNOTE = "footnote"


class Citation(DocumentModel):
    id: str
    note_id: str
    normalized_path: str
    heading_path: list[str] = Field(default_factory=list)
    block_id: str | None = None
    internal_block_id: str | None = None
    span: Span


class Heading(DocumentModel):
    id: str
    level: int = Field(ge=1, le=6)
    text: str
    path: list[str]
    parent_heading_id: str | None = None
    span: Span
    citation: Citation


class ContentBlock(DocumentModel):
    id: str
    block_type: BlockType
    text: str
    heading_id: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    explicit_block_id: str | None = None
    task_completed: bool | None = None
    language: str | None = None
    span: Span
    citation: Citation


class Link(DocumentModel):
    id: str
    kind: LinkKind
    source_note_id: str
    source_block_id: str | None = None
    target: str
    display_text: str | None = None
    fragment: str | None = None
    embedded: bool = False
    span: Span


class Tag(DocumentModel):
    id: str
    value: str
    span: Span


class InlineCode(DocumentModel):
    id: str
    text: str
    span: Span


class ParserFinding(DocumentModel):
    code: str
    severity: Literal["warning", "error"]
    message: str
    span: Span | None = None


class Note(DocumentModel):
    id: str
    normalized_path: str
    title: str
    source_sha256: str
    size_bytes: int = Field(ge=0)
    frontmatter: Frontmatter | None = None
    aliases: list[str] = Field(default_factory=list)
    headings: list[Heading] = Field(default_factory=list[Heading])
    blocks: list[ContentBlock] = Field(default_factory=list[ContentBlock])
    links: list[Link] = Field(default_factory=list[Link])
    tags: list[Tag] = Field(default_factory=list[Tag])
    inline_codes: list[InlineCode] = Field(default_factory=list[InlineCode])
    findings: list[ParserFinding] = Field(default_factory=list[ParserFinding])
    citation: Citation


class Vault(DocumentModel):
    id: str
    name: str
    note_count: int = Field(ge=0)


class ParsedNote(DocumentModel):
    note: Note
    source_text: str
