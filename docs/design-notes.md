# Cache design notes

## Scope

The cache is a local response store, not an embedding model. It removes repeated provider calls for identical normalized text.

## Keying

Whitespace normalization keeps prompts stable across editor wrapping. SHA-256 provides a fixed-width primary key and avoids storing raw text as the lookup key.

## Determinism

On a miss the CLI derives a vector from `sha256(key:counter)` chunks mapped to `[-1, 1]`. This keeps demos and tests repeatable without network access. The value is not semantic.

## Storage

`vector_cache` stores text, dimension, JSON vector, timestamps, and a hit counter. `accessed_at` supports retention by age; `created_at` remains available for diagnostics.

## Trade-offs

- JSON vectors trade compactness for readable debugging.
- One SQLite file keeps deployment simple but does not coordinate multiple writers across hosts.
- The cache trusts caller-supplied vectors after finite-number validation; it does not verify provider provenance.

## Exit codes

`veccache` returns `0` on success, `2` for validation or SQLite errors, and argparse's usual `2` for malformed command lines. Successful commands always write JSON to stdout.
