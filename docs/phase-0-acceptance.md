# Phase 0 Acceptance Checklist

- [x] Clean editable install with the `dev` extra succeeds in a separate environment.
- [x] Unit, property, integration, CLI, schema, and evaluation tests pass.
- [x] Ruff passes.
- [x] Pyright passes.
- [x] Checked-in JSON Schemas match generated contracts and validate as Draft 2020-12.
- [x] Synthetic vault inventory completes with the intentional malformed-YAML finding.
- [x] Real vault inventory succeeds outside the vault.
- [x] All 739 real source-file hashes are identical before and after inventory.
- [x] Excluded/sensitive paths and values are absent from manifests and output.
- [x] Git tracks no private vault content or runtime data.
- [x] Verification report records exact commands and results.

Phase 0 approval does not authorize Phase 1. Phase 1 requires explicit approval after this entire
checklist is proven.
