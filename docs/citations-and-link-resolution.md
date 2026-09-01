# Citation Specification and Link Resolution

## Citations

Note, heading, block, and search-result citations contain:

- normalized vault-relative path;
- heading path;
- explicit block ID when present;
- deterministic internal block ID when no explicit ID exists;
- one-based line range;
- character and UTF-8 byte spans;
- stable citation and target IDs.

Heading citations span the complete section through the next heading of equal or higher level;
nested subsection content is included.

Validation re-hashes current source bytes, checks bounds, and confirms indexed heading/block text
exists in the cited source span. It never modifies notes.

## Resolution rules

1. Empty targets resolve to the source note.
2. Relative Markdown targets resolve against the source note directory.
3. Explicit normalized paths win over basename matching.
4. Extensionless wikilinks consider `.md`, filename stem, and confirmed aliases.
5. One candidate resolves; zero becomes unresolved; multiple become ambiguous.
6. Heading fragments compare case-insensitively with hyphen/space normalization.
7. `^block` fragments resolve only explicit Obsidian block IDs.
8. Non-Markdown extensions become attachment references.
9. Embeds use typed embed edges.

Case-insensitive candidate indexes reflect Windows/Obsidian behavior. Duplicate filenames are
never silently disambiguated.
