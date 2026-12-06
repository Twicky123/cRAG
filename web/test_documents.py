from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
import sqlite3
import unittest
from documents import DocumentLibrary
from parsers import DocumentError, LlamaParse

class DocumentTests(unittest.TestCase):
    def library(self, directory):
        return DocumentLibrary(Path(directory), LlamaParse(''), lambda task,data,tokens:data['original'], Lock(), autostart=False)

    def test_owner_isolation_original_and_deduplication(self):
        with TemporaryDirectory() as d:
            lib=self.library(d);doc=lib.create('alice','note.md',b'# Note\nBudget 450 USD')
            self.assertEqual(lib.create('alice','other.md',b'# Note\nBudget 450 USD')['id'],doc['id'])
            self.assertEqual(lib.original('alice',doc['id'])[0].read_bytes(),b'# Note\nBudget 450 USD')
            self.assertEqual(lib.list('bob'),[])
            with self.assertRaises(DocumentError):lib.get('bob',doc['id'])
            with self.assertRaises(DocumentError):lib.context('bob',[doc['id']])

    def test_attachment_parses_without_vector_index_and_only_when_selected(self):
        with TemporaryDirectory() as d:
            lib=self.library(d);doc=lib.create('alice','budget.md','# 預算\n每月預算 450 元。'.encode())
            with self.assertRaises(DocumentError):lib.context('alice',[doc['id']])
            lib.process(doc['id']);result=lib.context('alice',[doc['id']])
            self.assertIn('450',result['sources'][0]['text'])
            self.assertEqual(result['sources'][0]['label'],'A1')
            self.assertEqual(result['attachments'][0]['id'],doc['id'])
            self.assertEqual(lib.context('alice',[])['sources'],[])
            self.assertFalse((Path(d)/'indices').exists())
            with sqlite3.connect(lib.path) as db:self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='indices'").fetchone())
            self.assertEqual(self.library(d).context('alice',[doc['id']])['sources'],result['sources'])

    def test_legacy_indices_are_preserved_but_never_read(self):
        with TemporaryDirectory() as d:
            lib=self.library(d)
            with sqlite3.connect(lib.path) as db:
                db.execute('CREATE TABLE indices(owner TEXT,kind TEXT,path TEXT)')
                db.execute('INSERT INTO indices VALUES(?,?,?)',('alice','pdf','not-a-real-index.db'))
            self.assertEqual(self.library(d).context('alice',[])['sources'],[])
            with sqlite3.connect(lib.path) as db:self.assertEqual(db.execute('SELECT count(*) FROM indices').fetchone()[0],1)

    def test_large_attachment_reports_truncation(self):
        with TemporaryDirectory() as d:
            lib=self.library(d);doc=lib.create('alice','long.md',('A'*9000).encode());lib.process(doc['id'])
            result=lib.context('alice',[doc['id']])
            self.assertTrue(result['attachments'][0]['truncated'])
            self.assertLessEqual(sum(len(s['text']) for s in result['sources']),6000)
            self.assertGreater(result['attachments'][0]['omitted_chunks'],0)

    def test_pdf_requires_key_before_external_work(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(DocumentError) as error:self.library(d).create('alice','x.pdf',b'%PDF-1.7\ncontents\n%%EOF')
            self.assertEqual(error.exception.status,503)

    def test_invalid_selections_rejected(self):
        with TemporaryDirectory() as d:
            for value in ('all',{},[1],['bad'],['a'*22]*4):
                with self.assertRaises(DocumentError):self.library(d).context('alice',value)

if __name__=='__main__':unittest.main()
