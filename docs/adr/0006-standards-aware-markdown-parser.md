# ADR 0006: Standards-aware Markdown parser

Status: Accepted

Use `markdown-it-py` for CommonMark structure and bounded regex only for Obsidian extensions.
Alternatives were a regex-only parser, rejected as structurally unsafe, and a native tree-sitter
stack, deferred because it adds platform complexity without improving the current fixture needs.
