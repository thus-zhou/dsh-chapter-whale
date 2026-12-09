# Agent contract v1

`agent.schema.json` is the reviewed contract from `docs/agent-refactor/契约/agent-v1.schema.json`.
It is the single source for DTO shape: Python services validate outbound objects and
TypeScript re-exports the same enums from `packages/workbench/src/contracts.ts`.

`validate.py` implements the subset of JSON Schema used by this contract with no
third-party dependency, so the packaged Python runtime can verify payloads.
`fixtures/` are the golden objects used by `tests/test_contracts.py` and by each
phase's adapter tests.  Any change to a fixture that the schema rejects is a bug.
