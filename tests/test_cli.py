import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import veccache


class CliJsonTest(unittest.TestCase):
    def test_get_emits_compact_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'cache.db'
            out = io.StringIO()
            with redirect_stdout(out):
                code = veccache.run(
                    ['get', 'alpha', '--db', str(db), '--dim', '4', '--json']
                )
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload['dim'], 4)
            self.assertFalse(payload['cached'])
            self.assertEqual(len(payload['vector']), 4)
