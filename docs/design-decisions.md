# Design decisions

## Explicit edges before inferred causality

The first release requires callers to declare dependencies. Explicit provenance
is testable and produces deterministic recovery sets. Inferred edges can be
added later without weakening the base contract.

## Standard library runtime

The package has no runtime dependencies. This keeps adapters easy to embed in
existing agent services and reduces version conflicts with orchestration
frameworks.

## Async public API

Agent tools commonly perform network I/O. The transaction API is async, while
`FunctionAdapter` accepts both synchronous and asynchronous functions.

## Compensation instead of pretend rollback

External systems do not share one database transaction. Reversa uses the term
compensation because a semantic undo is a new action with its own failure modes.

## Honest recovery boundary

Irreversible actions remain irreversible. The runtime records failed
compensations instead of hiding them or claiming that every side effect can be
rolled back.
