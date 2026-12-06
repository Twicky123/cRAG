"""Owner-scoped, atomic batches of diagram feedback; independent of LLM chat."""

from contextlib import closing
from pathlib import Path
import json
import os
import re
import secrets
import sqlite3


class ReviewError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


class DiagramReviews:
    def __init__(self, path, scene_path):
        self.path = Path(path)
        self.scene = json.loads(Path(scene_path).read_text(encoding='utf-8'))
        self.elements = {element['id']: element for element in self.scene['elements']}
        if len(self.elements) != len(self.scene['elements']):
            raise ValueError('Diagram element IDs must be unique')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with closing(self.connect()) as db, db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS diagram_review_batches (
                    id TEXT PRIMARY KEY, browser TEXT NOT NULL,
                    request_id TEXT NOT NULL, payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    UNIQUE(browser, request_id)
                );
                CREATE INDEX IF NOT EXISTS diagram_review_owner
                    ON diagram_review_batches(browser, created_at DESC);
            ''')

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def result(row):
        payload = json.loads(row['payload'])
        return {'id': row['id'], 'created_at': row['created_at'], 'status': 'submitted',
                'annotation_count': len(payload['annotations']), **payload}

    def list(self, browser):
        with closing(self.connect()) as db:
            rows = db.execute('''SELECT * FROM diagram_review_batches
                WHERE browser=? ORDER BY created_at DESC,rowid DESC LIMIT 20''', (browser,)).fetchall()
        return [{key: batch[key] for key in ['id', 'created_at', 'status', 'annotation_count', 'revision']}
                for batch in map(self.result, rows)]

    def read(self, browser, batch_id):
        with closing(self.connect()) as db:
            row = db.execute('SELECT * FROM diagram_review_batches WHERE browser=? AND id=?',
                             (browser, batch_id)).fetchone()
        if row is None:
            raise ReviewError(404, '找不到這批修改需求。')
        return self.result(row)

    def normalize(self, body):
        if not isinstance(body, dict):
            raise ReviewError(400, '註解格式錯誤。')
        if body.get('diagram_id') != self.scene['id'] or body.get('revision') != self.scene['revision']:
            raise ReviewError(409, '圖面版本已更新。請保留草稿，重新整理後確認再送出。')
        request_id = body.get('request_id')
        if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{20,64}', request_id):
            raise ReviewError(400, '送出識別碼無效，請重新整理後再試。')
        notes = body.get('annotations')
        if not isinstance(notes, list) or not 1 <= len(notes) <= len(self.elements):
            raise ReviewError(400, '請至少加入一則註解再送出。')
        normalized = []
        seen = set()
        for note in notes:
            if not isinstance(note, dict):
                raise ReviewError(400, '註解格式錯誤。')
            key = note.get('element_id')
            if not isinstance(key, str) or key not in self.elements or key in seen:
                raise ReviewError(400, '註解含有無效或重複的元素。')
            seen.add(key)
            comment, suggested = note.get('comment', ''), note.get('suggested_text', '')
            if (not isinstance(comment, str) or not isinstance(suggested, str)
                    or len(comment) > 2000 or len(suggested) > 800
                    or '\x00' in comment or '\x00' in suggested):
                raise ReviewError(400, '註解最多 2,000 字，建議文字最多 800 字。')
            if not comment.strip() and not suggested.strip():
                raise ReviewError(400, '請填寫修改意見或建議文字。')
            element = self.elements[key]
            normalized.append({'element_id': key, 'kind': element['kind'], 'label': element['label'],
                               'comment': comment.strip(), 'suggested_text': suggested.strip()})
        normalized.sort(key=lambda item: item['element_id'])
        return request_id, {'diagram_id': self.scene['id'], 'revision': self.scene['revision'],
                            'annotations': normalized}

    def submit(self, browser, body):
        request_id, payload = self.normalize(body)
        encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True)
        # An idempotency key survives a lost response, preventing duplicate batches.
        with closing(self.connect()) as db, db:
            db.execute('''INSERT OR IGNORE INTO diagram_review_batches(id,browser,request_id,payload)
                          VALUES(?,?,?,?)''', (secrets.token_urlsafe(16), browser, request_id, encoded))
            row = db.execute('SELECT * FROM diagram_review_batches WHERE browser=? AND request_id=?',
                             (browser, request_id)).fetchone()
            if row['payload'] != encoded:
                raise ReviewError(409, '這次送出內容已變更，請以新的送出識別碼重試。')
            return self.result(row)
