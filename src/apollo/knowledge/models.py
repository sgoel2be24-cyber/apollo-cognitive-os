"""Typed reproducible knowledge-graph models."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class GraphModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0"] = "1.0"


class GraphNodeType(StrEnum):
    NOTE = "note"
    HEADING = "heading"
    BLOCK = "block"
    TAG = "tag"
    ALIAS = "alias"
    UNRESOLVED_NOTE = "unresolved_note_reference"
    ATTACHMENT = "attachment_reference"


class GraphEdgeType(StrEnum):
    CONTAINS_HEADING = "contains_heading"
    CONTAINS_BLOCK = "contains_block"
    PARENT_HEADING = "parent_heading"
    LINKS_TO_NOTE = "links_to_note"
    LINKS_TO_HEADING = "links_to_heading"
    LINKS_TO_BLOCK = "links_to_block"
    EMBEDS = "embeds"
    TAGGED_WITH = "tagged_with"
    HAS_ALIAS = "has_alias"
    UNRESOLVED_REFERENCE = "unresolved_reference"


class ResolutionStatus(StrEnum):
    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    AMBIGUOUS = "ambiguous"
    ATTACHMENT = "attachment"


class GraphNode(GraphModel):
    id: str
    node_type: GraphNodeType
    note_id: str | None = None
    label: str
    properties: dict[str, Any] = Field(default_factory=dict[str, Any])


class GraphEdge(GraphModel):
    id: str
    source_id: str
    target_id: str
    edge_type: GraphEdgeType
    properties: dict[str, Any] = Field(default_factory=dict[str, Any])
