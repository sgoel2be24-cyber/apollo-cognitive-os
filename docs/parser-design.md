# Parser Design

The parser uses `markdown-it-py` CommonMark tokens with table, footnote, and task-list plugins.
Regular expressions are limited to bounded Obsidian syntax: wikilinks/embeds, tags, callouts,
explicit block IDs, and display math blocks.

It identifies frontmatter, titles, heading hierarchy, paragraphs, bullet and numbered lists,
task items, blockquotes, callouts, fenced code, inline code within source blocks, Markdown links,
wikilinks, embeds, tags, aliases, footnote blocks, tables, horizontal rules, HTML, math blocks,
and explicit Obsidian block IDs. Unsupported syntax remains source-preserving text.

Every heading and content block carries character, UTF-8 byte, and line ranges. CRLF and LF input
bytes are decoded without newline translation. Malformed frontmatter creates a finding while the
Markdown body continues parsing.

The parser never inserts block IDs or rewrites source material.
