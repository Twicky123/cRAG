from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from parsers import DocumentError, LlamaParse, validate_upload, split_blocks, rewrite_text


class ParserTests(unittest.TestCase):
    def test_magic_and_utf8_are_validated(self):
        self.assertEqual(validate_upload('note.MD', '# 規則\n預備金 6 個月'.encode()), 'text')
        for name, data in [('a.pdf', b'not pdf'), ('a.png', b'<html>'), ('a.md', b'\xff'), ('../x.md', b'ok')]:
            with self.subTest(name=name), self.assertRaises(DocumentError):
                validate_upload(name, data)

    def test_api_v2_multipart_nested_polling_and_pages(self):
        calls = []
        responses = iter([{'id':'job-1','status':'PENDING'},
                          {'job':{'status':'RUNNING'}},
                          {'job':{'status':'COMPLETED'}, 'markdown':{'pages':[
                              {'page_number':3,'markdown':'# Report\nRevenue 450 USD'}]}}])
        parser = LlamaParse('test-key', sleep=lambda _: None)
        parser.request = lambda method, path, body=None, content_type=None: (
            calls.append((method,path,body,content_type)) or next(responses))
        with TemporaryDirectory() as d:
            p = Path(d)/'original.pdf'; p.write_bytes(b'%PDF-1.7 test')
            blocks = parser.parse(p, 'report.pdf')
        self.assertEqual(blocks[0]['page'], 3)
        self.assertIn('450 USD', blocks[0]['text'])
        self.assertEqual(calls[0][1], '/api/v2/parse/upload')
        self.assertIn(b'name="configuration"', calls[0][2])
        self.assertIn(b'"tier":"agentic"', calls[0][2])
        self.assertIn('expand=markdown', calls[-1][1])

    def test_missing_key_and_empty_or_invalid_results_fail_closed(self):
        with self.assertRaises(DocumentError) as error:
            LlamaParse('').parse(Path('unused.pdf'), 'x.pdf')
        self.assertEqual(error.exception.status, 503)
        for result in [{'job':{'status':'FAILED'}}, {'job':{'status':'COMPLETED'},'markdown':{'pages':[]}}]:
            parser = LlamaParse('key', sleep=lambda _: None)
            parser.request = lambda method, *args, **kwargs: {'id':'job-1'} if method=='POST' else result
            with TemporaryDirectory() as d:
                p=Path(d)/'x.pdf';p.write_bytes(b'%PDF-test')
                with self.assertRaises(DocumentError): parser.parse(p, 'x.pdf')

    def test_chunking_preserves_unicode_pages_and_originals(self):
        original = '存款金額為450元。' * 200
        chunks = split_blocks([{'page':2,'text':original}], limit=500)
        self.assertEqual(''.join(c['original_text'] for c in chunks), original)
        self.assertTrue(all(c['page']==2 and len(c['original_text'])<=500 for c in chunks))

    def test_rewrite_rejects_changed_numbers_and_preserves_tables(self):
        changed = lambda task, data, tokens: 'Revenue is 900 USD.'
        self.assertEqual(rewrite_text('Revenue is 450 USD.', changed), ('Revenue is 450 USD.', 'original_fallback'))
        table = '| item | value |\n|---|---|\n| A | 450 |'
        self.assertEqual(rewrite_text(table, changed), (table,'structured_original'))

if __name__ == '__main__': unittest.main()
