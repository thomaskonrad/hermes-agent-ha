"""The VM may emit arbitrary data: readiness and diagnostics must be allowlisted."""
import unittest
import boot


class BootTests(unittest.TestCase):
    def test_guest_output_cannot_become_a_receipt(self):
        data = b'FAKE-TEST-private\r\n[ 1.234] Linux version 6.18 private\nHome Assistant OS 18.4 private'
        self.assertEqual(boot.classify(data), {'kernel', 'haos'})

    def test_landing_or_malformed_json_is_not_core(self):
        for body in (b'{"message":"ok"}', b'<html>Home Assistant</html>', b'[]',
                     b'[{"step":"user","done":0}]'):
            self.assertFalse(boot.fresh(body))
        self.assertTrue(boot.fresh(b'[{"step":"user","done":false}]'))
