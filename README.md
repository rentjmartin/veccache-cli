# veccache-cli

SQLite-backed response cache for text-to-vector workloads. The CLI normalizes input text, keys entries by SHA-256 content hash, and stores vectors as JSON in a local database.

## Quick start

python -m veccache get "cache this prompt" --db cache.db --dim 4

```json
{
  "cached": false,
  "dim": 4,
  "hash": "9f2c...",
  "hits": 1,
  "text": "cache this prompt",
  "vector": [-0.41, 0.77, -0.08, 0.35]
}
```

Run the same command again; `cached` becomes `true` and `hits` increments.

## Commands

| Command | Purpose |
| --- | --- |
| `veccache get TEXT --db PATH [--dim N] [--json]` | Fetch a cached vector or create a deterministic one on a miss. |
| `veccache put TEXT --vector JSON --db PATH` | Store a caller-supplied vector. |
| `veccache stats --db PATH` | Print entry and hit counters. |
| `veccache purge --older-than SECONDS --db PATH` | Delete entries not accessed within the supplied age. |

Options may appear before or after the subcommand.

## Output format

`get` and `put` return an object with `hash`, `text`, `dim`, `vector`, `hits`, and `cached`. Use `--json` for a single-line object suitable for pipes.

`stats` returns:

```json
{
  "entries": 12,
  "hits": 41,
  "max_dim": 64
}
```

`purge` returns the number of deleted rows:

```json
{
  "deleted": 3
}
```

## How it works

- Text is normalized by collapsing runs of whitespace and trimming ends.
- The normalized text is hashed with SHA-256; that digest is the primary key.
- On a cache miss, `get` derives a repeatable pseudo-vector from the key so local demos and tests do not need model credentials.
- `put` replaces the generated vector with a provider response.
- `hits` and `accessed_at` are updated on reads so `purge` can enforce retention.

## Development and tests

python -m unittest discover -s tests -v
python -m py_compile veccache.py

The project uses only the Python standard library and requires Python 3.10 or newer.

## Limitations

The built-in vector is a deterministic placeholder, not a semantic embedding. For production retrieval, populate the cache through `put` with vectors from the embedding provider you already use. SQLite is the only storage backend, and purge decisions depend on access time rather than creation time.
