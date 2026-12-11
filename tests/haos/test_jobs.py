import unittest
from jobs import result


class JobTests(unittest.TestCase):
    def test_running_job_is_not_misreported_as_refused(self):
        self.assertEqual(result({'done': False, 'errors': []}), 'running')
        self.assertEqual(result({'done': None, 'errors': []}), 'running')
        self.assertEqual(result({'done': True, 'errors': []}), 'completed')
        self.assertEqual(result({'done': True, 'errors': ['FAKE-TEST-private']}), 'failed')
