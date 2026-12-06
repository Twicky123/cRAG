from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from reviews import DiagramReviews, ReviewError


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.scene = {'id': 'crag-architecture', 'revision': 'test-revision',
                      'elements': [{'id': 'A06', 'kind': 'node', 'label': 'FTS5 文字倒排索引'},
                                   {'id': 'E01', 'kind': 'edge', 'label': 'CHUNK → FTS5'}]}
        self.scene_path = self.path / 'scene.json'
        self.scene_path.write_text(json.dumps(self.scene))
        self.store = DiagramReviews(self.path / 'reviews.db', self.scene_path)

    def payload(self):
        return {'diagram_id': 'crag-architecture', 'revision': 'test-revision',
                'request_id': 'request-token-00000000001',
                'annotations': [{'element_id': 'A06', 'comment': '  把查詢階段說清楚  ',
                                 'suggested_text': 'FTS5 索引\nBM25 查詢評分'},
                                {'element_id': 'E01', 'comment': '這個箭頭改成虛線'}]}

    def test_batch_is_durable_and_owner_scoped(self):
        batch = self.store.submit('browser-a', self.payload())
        self.assertEqual(batch['annotation_count'], 2)
        reloaded = DiagramReviews(self.path / 'reviews.db', self.scene_path)
        saved = reloaded.read('browser-a', batch['id'])
        self.assertEqual(saved['annotations'][0]['comment'], '把查詢階段說清楚')
        self.assertEqual(saved['annotations'][0]['label'], 'FTS5 文字倒排索引')
        self.assertEqual(saved['status'], 'submitted')
        self.assertEqual(len(reloaded.list('browser-a')), 1)
        self.assertEqual(reloaded.list('browser-b'), [])
        with self.assertRaises(ReviewError) as error:
            reloaded.read('browser-b', batch['id'])
        self.assertEqual(error.exception.status, 404)

    def test_retry_is_idempotent_but_changed_payload_conflicts(self):
        first = self.store.submit('browser-a', self.payload())
        retry = self.store.submit('browser-a', self.payload())
        self.assertEqual(first['id'], retry['id'])
        self.assertEqual(len(self.store.list('browser-a')), 1)
        changed = self.payload()
        changed['annotations'][0]['comment'] = '另一段意見'
        with self.assertRaises(ReviewError) as error:
            self.store.submit('browser-a', changed)
        self.assertEqual(error.exception.status, 409)

    def test_stale_revision_and_unknown_elements_are_rejected(self):
        for key, value in [('revision', 'old-revision'), ('diagram_id', 'wrong-diagram')]:
            payload = self.payload()
            payload[key] = value
            with self.assertRaises(ReviewError) as error:
                self.store.submit('browser-a', payload)
            self.assertEqual(error.exception.status, 409)
        payload = self.payload()
        payload['annotations'][0]['element_id'] = '../not-an-element'
        with self.assertRaises(ReviewError):
            self.store.submit('browser-a', payload)
        self.assertEqual(self.store.list('browser-a'), [])

    def test_invalid_or_duplicate_notes_never_save_partial_batch(self):
        for value in [[], [self.payload()['annotations'][0]] * 2,
                      [{'element_id': 'A06', 'comment': '  '}],
                      [{'element_id': 'A06', 'comment': 'a' * 2001}],
                      [{'element_id': 'A06', 'comment': 42}]]:
            payload = self.payload()
            payload['annotations'] = value
            with self.assertRaises(ReviewError):
                self.store.submit('browser-a', payload)
        self.assertEqual(self.store.list('browser-a'), [])

    def test_markup_is_stored_as_text_and_original_label_is_server_owned(self):
        payload = self.payload()
        payload['annotations'][0].update(comment='<img src=x onerror=alert(1)>', label='forged')
        batch = self.store.submit('browser-a', payload)
        self.assertEqual(batch['annotations'][0]['comment'], '<img src=x onerror=alert(1)>')
        self.assertEqual(batch['annotations'][0]['label'], 'FTS5 文字倒排索引')


if __name__ == '__main__':
    unittest.main()
