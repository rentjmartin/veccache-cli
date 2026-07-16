'''SQLite-backed cache for deterministic text-to-vector responses.'''

import argparse
import hashlib
import json
import math
import sqlite3
import sys
import time
from pathlib import Path
from typing import Sequence

DEFAULT_DIM = 64
DEFAULT_DB = 'cache.db'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS vector_cache (
    content_hash TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector TEXT NOT NULL,
    created_at REAL NOT NULL,
    accessed_at REAL NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_vector_cache_accessed
    ON vector_cache (accessed_at);
'''


class CacheError(ValueError):
    '''Raised when cache input or stored data is invalid.'''


def normalize_text(text):
    '''Collapse whitespace so equivalent prompts share a cache entry.'''
    return ' '.join(text.split())


def content_key(text):
    '''Return the stable SHA-256 key for normalized text.'''
    normalized = normalize_text(text)
    if not normalized:
        raise CacheError('text must contain at least one non-space character')
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def deterministic_vector(key, dim=DEFAULT_DIM):
    '''Derive a repeatable pseudo-embedding from a content key.'''
    if dim < 1 or dim > 4096:
        raise CacheError('dim must be between 1 and 4096')
    values = []
    counter = 0
    while len(values) < dim:
        digest = hashlib.sha256(f'{key}:{counter}'.encode('ascii')).digest()
        for offset in range(0, len(digest), 8):
            if len(values) == dim:
                break
            chunk = int.from_bytes(digest[offset:offset + 8], 'big')
            value = (chunk / 2**64) * 2.0 - 1.0
            values.append(round(value, 6))
        counter += 1
    return values


def validate_vector(vector, dim=None):
    '''Validate a numeric vector and optionally enforce its dimension.'''
    if not isinstance(vector, (list, tuple)) or not vector:
        raise CacheError('vector must be a non-empty JSON array')
    if dim is not None and len(vector) != dim:
        raise CacheError(f'vector length {len(vector)} does not match dim {dim}')
    clean = []
    for value in vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise CacheError('vector values must be numbers')
        number = float(value)
        if not math.isfinite(number):
            raise CacheError('vector values must be finite')
        clean.append(round(number, 6))
    return clean


def connect(db_path):
    '''Open the cache database and ensure its schema exists.'''
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _row_payload(row, cached):
    return {
        'hash': row['content_hash'],
        'text': row['text'],
        'dim': row['dim'],
        'vector': json.loads(row['vector']),
        'hits': row['hits'],
        'cached': cached,
    }


def get_vector(conn, text, dim=DEFAULT_DIM):
    '''Fetch a cached vector, creating a deterministic entry on a miss.'''
    key = content_key(text)
    now = time.time()
    row = conn.execute(
        'SELECT * FROM vector_cache WHERE content_hash = ?', (key,)
    ).fetchone()
    if row is not None:
        conn.execute(
            'UPDATE vector_cache SET hits = hits + 1, accessed_at = ? '
            'WHERE content_hash = ?',
            (now, key),
        )
        conn.commit()
        row = conn.execute(
            'SELECT * FROM vector_cache WHERE content_hash = ?', (key,)
        ).fetchone()
        return _row_payload(row, cached=True)
    vector = deterministic_vector(key, dim)
    conn.execute(
        'INSERT INTO vector_cache '
        '(content_hash, text, dim, vector, created_at, accessed_at, hits) '
        'VALUES (?, ?, ?, ?, ?, ?, 1)',
        (key, normalize_text(text), dim, json.dumps(vector), now, now),
    )
    conn.commit()
    row = conn.execute(
        'SELECT * FROM vector_cache WHERE content_hash = ?', (key,)
    ).fetchone()
    return _row_payload(row, cached=False)


def put_vector(conn, text, vector):
    '''Insert or replace a vector supplied by the caller.'''
    key = content_key(text)
    clean = validate_vector(vector)
    now = time.time()
    conn.execute(
        'INSERT INTO vector_cache '
        '(content_hash, text, dim, vector, created_at, accessed_at, hits) '
        'VALUES (?, ?, ?, ?, ?, ?, 0) '
        'ON CONFLICT(content_hash) DO UPDATE SET '
        'text = excluded.text, dim = excluded.dim, vector = excluded.vector, '
        'accessed_at = excluded.accessed_at',
        (key, normalize_text(text), len(clean), json.dumps(clean), now, now),
    )
    conn.commit()
    row = conn.execute(
        'SELECT * FROM vector_cache WHERE content_hash = ?', (key,)
    ).fetchone()
    return _row_payload(row, cached=False)


def cache_stats(conn):
    '''Return aggregate counters for the cache database.'''
    row = conn.execute(
        'SELECT COUNT(*) AS entries, COALESCE(SUM(hits), 0) AS hits, '
        'COALESCE(MAX(dim), 0) AS max_dim FROM vector_cache'
    ).fetchone()
    return {
        'entries': row['entries'],
        'hits': row['hits'],
        'max_dim': row['max_dim'],
    }


def purge_older_than(conn, seconds):
    '''Delete entries not accessed within the supplied age in seconds.'''
    if seconds < 0:
        raise CacheError('older-than seconds must be zero or greater')
    cutoff = time.time() - seconds
    cursor = conn.execute(
        'DELETE FROM vector_cache WHERE accessed_at < ?', (cutoff,)
    )
    conn.commit()
    return cursor.rowcount


def _vector_arg(raw):
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CacheError(f'invalid vector JSON: {exc.msg}') from exc
    return validate_vector(parsed)


def _add_db(cmd):
    cmd.add_argument('--db', default=argparse.SUPPRESS, help='SQLite cache path')


def build_parser():
    '''Build the command-line interface.'''
    parser = argparse.ArgumentParser(
        prog='veccache',
        description='Cache text-to-vector responses in SQLite.',
    )
    parser.add_argument('--db', default=DEFAULT_DB, help='SQLite cache path')
    sub = parser.add_subparsers(dest='command', required=True)

    get_cmd = sub.add_parser('get', help='fetch or create a cached vector')
    get_cmd.add_argument('text', help='text to look up')
    get_cmd.add_argument('--dim', type=int, default=DEFAULT_DIM, help='miss vector size')
    get_cmd.add_argument('--json', action='store_true', help='emit one-line JSON')
    _add_db(get_cmd)

    put_cmd = sub.add_parser('put', help='store a supplied vector')
    put_cmd.add_argument('text', help='text to associate with the vector')
    put_cmd.add_argument('--vector', required=True, help='JSON array of numbers')
    put_cmd.add_argument('--json', action='store_true', help='emit one-line JSON')
    _add_db(put_cmd)

    stats_cmd = sub.add_parser('stats', help='show cache counters')
    _add_db(stats_cmd)

    purge_cmd = sub.add_parser('purge', help='delete stale entries')
    purge_cmd.add_argument('--older-than', type=float, required=True, help='age in seconds')
    _add_db(purge_cmd)
    return parser


def _emit(payload, as_json):
    if as_json:
        print(json.dumps(payload, sort_keys=True))
        return
    print(json.dumps(payload, indent=2, sort_keys=True))


def run(argv=None):
    '''Run a CLI command and return a process exit code.'''
    parser = build_parser()
    args = parser.parse_args(argv)
    conn = None
    try:
        conn = connect(args.db)
        if args.command == 'get':
            payload = get_vector(conn, args.text, args.dim)
            _emit(payload, args.json)
        elif args.command == 'put':
            payload = put_vector(conn, args.text, _vector_arg(args.vector))
            _emit(payload, args.json)
        elif args.command == 'stats':
            _emit(cache_stats(conn), False)
        elif args.command == 'purge':
            deleted = purge_older_than(conn, args.older_than)
            _emit({'deleted': deleted}, False)
    except (CacheError, sqlite3.Error) as exc:
        print(f'veccache: {exc}', file=sys.stderr)
        return 2
    finally:
        if conn is not None:
            conn.close()
    return 0


def main():
    '''Console entry point.'''
    return run(sys.argv[1:])


if __name__ == '__main__':
    raise SystemExit(main())
