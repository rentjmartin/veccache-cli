import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import veccache


class KeyTests(unittest.TestCase):
    def test_normalize_collapses_whitespace(self):
        self.assertEqual(veccache.normalize_text('  alpha   beta '), 'alpha beta')

    def test_content_key_is_stable(self):
        self.assertEqual(
            veccache.content_key('alpha  beta'),
            veccache.content_key('alpha beta'),
        )

    def test_blank_text_is_rejected(self):
        with self.assertRaises(veccache.CacheError):
            veccache.content_key('   ')


class VectorTests(unittest.TestCase):
    def test_deterministic_vector_is_repeatable(self):
        first = veccache.deterministic_vector('abc', 6)
        second = veccache.deterministic_vector('abc', 6)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 6)

    def test_dimension_is_enforced(self):
        with self.assertRaises(veccache.CacheError):
            veccache.validate_vector([1.0, 2.0], dim=3)

    def test_non_finite_values_are_rejected(self):
        with self.assertRaises(veccache.CacheError):
            veccache.validate_vector([1.0, float('nan')])


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'cache.db'
        self.conn = veccache.connect(self.db)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_get_creates_then_hits(self):
        first = veccache.get_vector(self.conn, 'hello', 8)
        second = veccache.get_vector(self.conn, 'hello', 8)
        self.assertFalse(first['cached'])
        self.assertTrue(second['cached'])
        self.assertEqual(second['hits'], 2)
        self.assertEqual(len(second['vector']), 8)

    def test_put_stores_supplied_vector(self):
        payload = veccache.put_vector(self.conn, 'alpha', [0.25, -0.5])
        self.assertEqual(payload['dim'], 2)
        self.assertEqual(payload['vector'], [0.25, -0.5])

    def test_purge_removes_stale_rows(self):
        veccache.get_vector(self.conn, 'old', 4)
        self.conn.execute('UPDATE vector_cache SET accessed_at = 0')
        self.conn.commit()
        deleted = veccache.purge_older_than(self.conn, 60)
        self.assertEqual(deleted, 1)

    def test_cli_get_emits_json(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = veccache.run(
                ['get', 'hello', '--db', str(self.db), '--dim', '4', '--json']
            )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload['dim'], 4)
        self.assertEqual(len(payload['vector']), 4)
