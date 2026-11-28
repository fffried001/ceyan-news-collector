"""One local SQLite journal. Source failures never remove previously collected news."""
import json
import sqlite3
from pathlib import Path


class Journal:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS documents(
              id TEXT PRIMARY KEY, source_id TEXT NOT NULL, version TEXT NOT NULL,
              title TEXT NOT NULL, body TEXT NOT NULL, published_at TEXT, payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS documents_source ON documents(source_id, published_at);
            CREATE TABLE IF NOT EXISTS versions(
              id TEXT NOT NULL, version TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(id,version));
            CREATE TABLE IF NOT EXISTS source_state(
              id TEXT PRIMARY KEY, cursor TEXT, next_due REAL NOT NULL, failures INTEGER NOT NULL,
              status TEXT NOT NULL, error TEXT, checked_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs(
              sequence INTEGER PRIMARY KEY AUTOINCREMENT, checked_at TEXT NOT NULL,
              source_id TEXT NOT NULL, payload TEXT NOT NULL);
        ''')

    def close(self):
        self.db.close()

    def state(self, source):
        row = self.db.execute('SELECT cursor,next_due,failures FROM source_state WHERE id=?', (source,)).fetchone()
        return {'cursor': row[0], 'next_due': row[1], 'failures': row[2]} if row else {'cursor': None, 'next_due': 0, 'failures': 0}

    def save(self, result, checked_at, next_due, failures):
        added = revised = 0
        with self.db:
            for d in result.documents:
                version = d.version
                old = self.db.execute('SELECT version FROM documents WHERE id=?', (d.id,)).fetchone()
                if old and old[0] == version:
                    continue
                value = {**d.model_dump(), 'version': version}
                payload = json.dumps(value, ensure_ascii=False)
                self.db.execute('INSERT OR IGNORE INTO versions VALUES(?,?,?)', (d.id, version, payload))
                self.db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?,?)',
                    (d.id, d.source_id, version, d.title, d.body, d.published_at, payload))
                added += old is None
                revised += old is not None
            self.db.execute('INSERT OR REPLACE INTO source_state VALUES(?,?,?,?,?,?,?)',
                (result.source_id, result.cursor, next_due, failures, result.status, result.error, checked_at))
            summary = {'source': result.source_id, 'status': result.status, 'count': len(result.documents),
                       'added': added, 'revised': revised, 'error': result.error,
                       'coverage': result.coverage, 'next_due': next_due}
            self.db.execute('INSERT INTO runs(checked_at,source_id,payload) VALUES(?,?,?)',
                (checked_at, result.source_id, json.dumps(summary, ensure_ascii=False)))
        return summary

    def search(self, source=None, query=None, limit=20):
        clauses, values = [], []
        if source:
            clauses.append('source_id=?'); values.append(source)
        if query:
            clauses.append('(title LIKE ? OR body LIKE ?)'); values.extend(['%' + query + '%'] * 2)
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        rows = self.db.execute('SELECT payload FROM documents' + where + ' ORDER BY published_at DESC,id LIMIT ?',
                               [*values, max(1, min(limit, 10000))])
        return [json.loads(row[0]) for row in rows]
