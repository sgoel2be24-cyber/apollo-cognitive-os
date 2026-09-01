# Canonical Document Model and Identifier Strategy

Versioned Pydantic models represent vaults, notes, frontmatter, headings, blocks, links, tags,
citations, graph nodes/edges, parsed notes, retrieval results, and findings. Generated Draft
2020-12 JSON Schemas are checked in under `schemas/` and tested for drift.

IDs use a SHA-256 digest over a domain prefix plus normalized structural components:

- note: case-folded normalized vault-relative path;
- heading: note ID, heading path, and source line;
- block: note ID, source line, block type, and content digest;
- link/tag occurrence: note or tag plus source position;
- graph edge: source, type, target, and deterministic properties;
- unresolved/attachment nodes: normalized reference value and state.

IDs never use absolute paths, time, random UUIDs, object identity, database order, or insertion
order. The 96-bit displayed digest is namespaced by object type. A collision would violate a
database primary key and fail the transaction rather than silently merge objects.
