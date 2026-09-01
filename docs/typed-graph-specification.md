# Typed Graph Specification

Node types: note, heading, block, tag, alias, unresolved-note reference, and attachment reference.

Edge types: contains heading, contains block, parent heading, links to note, links to heading,
links to block, embeds, tagged with, has alias, and unresolved reference.

Nodes and edges use stable structural IDs and sorted construction inputs. Rebuilding the same
vault produces byte-equivalent logical graph rows. Findings accompany ambiguous and unresolved
references. The graph is a rebuildable SQLite projection, not a second source of truth.

Sequential edges are intentionally deferred because structural containment and explicit links
provide the current vertical slice's useful relationships without graph noise.
