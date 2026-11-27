"""Offline regression tests for resumable index builds; no API calls."""
import json
import tempfile
import unittest
from unittest.mock import patch, call
from pathlib import Path
import numpy as np
from src.rag.config import DIMENSIONS
from src.rag.index import build_index, _rate_limit_delay


class TestIndexCheckpoint(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.source = root / 'chunks.json'
        self.index = root / 'catalog_index.npz'
        self.partial = root / 'catalog_index.partial.npz'
        self.chunks = [{'chunk_id': str(i), 'text': str(i),
                        'metadata': {'catalog_year': '2026-2027', 'section': 'Test'}}
                       for i in range(5)]
        self.source.write_text(json.dumps({'chunks': self.chunks, 'page_basis': 'printed',
                                          'skipped_rows': []}), encoding='utf-8')
        self.calls = []

    def embed(self, texts, **kwargs):
        ids = [int(t.split('\n')[-1]) for t in texts]
        self.calls.extend(ids)
        result = np.zeros((len(ids), DIMENSIONS), dtype=np.float32)
        for i, n in enumerate(ids):
            result[i, n] = 1
        return result

    def interrupt(self):
        def fail_second(texts, **kwargs):
            if self.calls:
                raise RuntimeError('simulated API failure')
            return self.embed(texts, **kwargs)
        with self.assertRaises(RuntimeError):
            build_index(self.source, self.index, 2, fail_second, resume=True)
        self.assertEqual(self.calls, [0, 1])
        self.assertTrue(self.partial.exists())
        self.assertFalse(self.index.exists())

    def test_resume_skips_completed_batches_and_preserves_order(self):
        self.interrupt()
        self.calls.clear()
        self.assertEqual(build_index(self.source, self.index, 3, self.embed, resume=True), 5)
        self.assertEqual(self.calls, [2, 3, 4])
        self.assertFalse(self.partial.exists())
        with np.load(self.index, allow_pickle=False) as saved:
            np.testing.assert_array_equal(saved['vectors'], np.eye(5, DIMENSIONS, dtype=np.float32))
            meta = json.loads(saved['metadata'].item())
            self.assertEqual(meta['version'], 2)
            self.assertEqual(meta['chunks'], self.chunks)

    def test_changed_source_rejected_before_embedding(self):
        self.interrupt()
        self.source.write_bytes(self.source.read_bytes() + b'\n')
        self.calls.clear()
        with self.assertRaisesRegex(ValueError, 'Incompatible checkpoint'):
            build_index(self.source, self.index, 2, self.embed, resume=True)
        self.assertEqual(self.calls, [])
        self.assertTrue(self.partial.exists())

    def test_existing_index_preserved_on_failure(self):
        build_index(self.source, self.index, 2, self.embed)
        original = self.index.read_bytes()
        def fail(*args, **kwargs):
            raise RuntimeError('simulated API failure')
        with self.assertRaises(RuntimeError):
            build_index(self.source, self.index, 2, fail, resume=True)
        self.assertEqual(self.index.read_bytes(), original)

    def test_successful_checkpoint_build(self):
        self.assertEqual(build_index(self.source, self.index, 2, self.embed, resume=True), 5)
        self.assertEqual(self.calls, list(range(5)))
        self.assertTrue(self.index.exists())
        self.assertFalse(self.partial.exists())


    @patch('src.rag.index.time.sleep')
    def test_wrapped_rate_limit_retries_only_failed_batch(self, sleep):
        self.interrupt()  # Existing checkpoint with first two vectors.
        self.calls.clear()
        attempts = []
        def limited(texts, **kwargs):
            attempts.append(list(texts))
            if len(attempts) == 1:
                try:
                    raise RuntimeError("429 RESOURCE_EXHAUSTED. Embed content tokens per minute limit exceeded on Free Tier. Please retry in 33.477207022s. {'retryDelay': '33s'}")
                except RuntimeError as cause:
                    raise RuntimeError('LangChain embedding error') from cause
            return self.embed(texts, **kwargs)
        self.assertEqual(build_index(self.source, self.index, 2, limited,
                                     resume=True, batch_delay=15), 5)
        self.assertEqual(attempts[0], attempts[1])
        self.assertEqual(self.calls, [2, 3, 4])
        self.assertEqual(sleep.call_args_list, [call(36), call(15)])
        self.assertFalse(self.partial.exists())
        with np.load(self.index, allow_pickle=False) as saved:
            np.testing.assert_array_equal(saved['vectors'], np.eye(5, DIMENSIONS, dtype=np.float32))

    @patch('src.rag.index.time.sleep')
    def test_exponential_backoff_without_retry_hint(self, sleep):
        attempts = 0
        def limited(texts, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts <= 3:
                raise RuntimeError('429 RESOURCE_EXHAUSTED')
            return self.embed(texts, **kwargs)
        build_index(self.source, self.index, 5, limited, resume=True)
        self.assertEqual(sleep.call_args_list, [call(15), call(30), call(60)])
        self.assertEqual(self.calls, list(range(5)))

    @patch('src.rag.index.time.sleep')
    def test_retry_limit_keeps_checkpoint(self, sleep):
        self.interrupt()
        original = self.partial.read_bytes()
        def limited(*args, **kwargs):
            raise RuntimeError('429 RESOURCE_EXHAUSTED')
        with self.assertRaisesRegex(RuntimeError, '429'):
            build_index(self.source, self.index, 2, limited, resume=True, max_retries=2)
        self.assertEqual(sleep.call_args_list, [call(15), call(30)])
        self.assertEqual(self.partial.read_bytes(), original)
        self.assertFalse(self.index.exists())

    @patch('src.rag.index.time.sleep')
    def test_permanent_errors_fail_without_sleep(self, sleep):
        for message in ['403 PERMISSION_DENIED', '429 RESOURCE_EXHAUSTED: requests per day',
                        '429 RESOURCE_EXHAUSTED: RequestsPerDayPerProject',
                        "429 RESOURCE_EXHAUSTED: {'quotaValue': '0'}",
                        '429 RESOURCE_EXHAUSTED: limit: 0']:
            with self.subTest(message=message):
                def fail(*args, **kwargs):
                    raise RuntimeError(message)
                with self.assertRaises(RuntimeError):
                    build_index(self.source, self.index, 2, fail, resume=True)
        sleep.assert_not_called()

    @patch('src.rag.index.time.sleep')
    def test_pacing_only_between_successful_batches(self, sleep):
        build_index(self.source, self.index, 2, self.embed, resume=True, batch_delay=15)
        self.assertEqual(sleep.call_args_list, [call(15), call(15)])
        self.assertEqual(self.calls, list(range(5)))

    def test_retry_hint_and_status_code(self):
        error = RuntimeError("quota exhausted: {'retryDelay': '33s'}")
        error.code = 429
        self.assertEqual(_rate_limit_delay(error), 33)
        self.assertIsNone(_rate_limit_delay(RuntimeError('unrelated failure 429')))
        for delay in [-1, float('nan'), float('inf')]:
            with self.assertRaises(ValueError):
                build_index(self.source, self.index, batch_delay=delay)
        with self.assertRaises(ValueError):
            build_index(self.source, self.index, max_retries=-1)


if __name__ == '__main__':
    unittest.main()
