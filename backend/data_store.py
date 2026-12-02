import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path


class DataStore:
    def __init__(self, database):
        self.database = Path(database)
        self._lock = threading.Lock()
        self._ready = False

    @contextmanager
    def connect(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        try:
            with self._lock:
                if not self._ready:
                    connection.executescript('''
                        CREATE TABLE IF NOT EXISTS datasets (
                            id TEXT PRIMARY KEY,
                            email TEXT NOT NULL,
                            filename TEXT NOT NULL,
                            content TEXT NOT NULL,
                            created_at REAL NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS chat_messages (
                            id TEXT PRIMARY KEY,
                            email TEXT NOT NULL,
                            dataset_id TEXT,
                            role TEXT NOT NULL,
                            content TEXT NOT NULL,
                            created_at REAL NOT NULL
                        );
                        CREATE INDEX IF NOT EXISTS datasets_email ON datasets(email);
                        CREATE INDEX IF NOT EXISTS chat_email_dataset ON chat_messages(email, dataset_id);
                        CREATE TABLE IF NOT EXISTS conversations (
                            id TEXT PRIMARY KEY, email TEXT NOT NULL, title TEXT NOT NULL,
                            datasets TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS conversation_messages (
                            id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                            role TEXT NOT NULL, content TEXT NOT NULL, created_at REAL NOT NULL
                        );
                        CREATE INDEX IF NOT EXISTS conversations_email ON conversations(email, updated_at);
                        CREATE TABLE IF NOT EXISTS data_migrations (name TEXT PRIMARY KEY);
                        INSERT OR IGNORE INTO conversations
                        SELECT 'legacy-' || d.id, d.email, d.filename,
                            json_array(json_object('filename', d.filename, 'rows', json(d.content))),
                            MIN(m.created_at), MAX(m.created_at)
                        FROM datasets d JOIN chat_messages m ON m.dataset_id = d.id AND m.email = d.email
                        WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'conversation_history_v1')
                        GROUP BY d.id;
                        INSERT OR IGNORE INTO conversation_messages
                        SELECT m.id, 'legacy-' || m.dataset_id, m.role, m.content, m.created_at
                        FROM chat_messages m JOIN conversations c ON c.id = 'legacy-' || m.dataset_id AND c.email = m.email;
                        INSERT OR IGNORE INTO data_migrations VALUES ('conversation_history_v1');
                    ''')
                    self._ready = True
            with connection:
                yield connection
        finally:
            connection.close()

    def save_dataset(self, email, filename, rows):
        dataset_id = uuid.uuid4().hex
        import time
        content = json.dumps(rows, ensure_ascii=False)
        with self.connect() as db:
            # Serialize the lookup and insert so concurrent saves reuse the same file.
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute(
                'SELECT id FROM datasets WHERE email = ? AND filename = ? AND content = ? '
                'ORDER BY created_at DESC, id DESC LIMIT 1',
                (email, filename, content),
            ).fetchone()
            if existing:
                return existing['id']
            db.execute(
                'INSERT INTO datasets(id, email, filename, content, created_at) VALUES (?, ?, ?, ?, ?)',
                (dataset_id, email, filename, content, time.time()),
            )
        return dataset_id

    def create_conversation(self, email, title, datasets):
        import time
        conversation_id = uuid.uuid4().hex
        with self.connect() as db:
            db.execute('INSERT INTO conversations VALUES (?, ?, ?, ?, ?, ?)',
                       (conversation_id, email, title, json.dumps(datasets, ensure_ascii=False), time.time(), time.time()))
        return conversation_id

    def list_conversations(self, email):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                'SELECT id, title, updated_at FROM conversations WHERE email = ? ORDER BY updated_at DESC', (email,))]

    def get_conversation(self, email, conversation_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM conversations WHERE id = ? AND email = ?', (conversation_id, email)).fetchone()
            if not row:
                return None
            result = dict(row)
            result['datasets'] = json.loads(result['datasets'])
            result['messages'] = [dict(message) for message in db.execute(
                'SELECT role, content FROM conversation_messages WHERE conversation_id = ? ORDER BY created_at, rowid', (conversation_id,))]
            return result

    def save_conversation_turn(self, email, conversation_id, question, answer):
        import time
        with self.connect() as db:
            if not db.execute('SELECT id FROM conversations WHERE id = ? AND email = ?', (conversation_id, email)).fetchone():
                return False
            for role, content in [('user', question), ('assistant', answer)]:
                db.execute('INSERT INTO conversation_messages VALUES (?, ?, ?, ?, ?)',
                           (uuid.uuid4().hex, conversation_id, role, content, time.time()))
            db.execute('UPDATE conversations SET updated_at = ? WHERE id = ?', (time.time(), conversation_id))
        return True

    def edit_conversation(self, email, conversation_id, title=None):
        with self.connect() as db:
            if title is None:
                return db.execute('DELETE FROM conversations WHERE id = ? AND email = ?', (conversation_id, email)).rowcount > 0
            return db.execute('UPDATE conversations SET title = ? WHERE id = ? AND email = ?', (title, conversation_id, email)).rowcount > 0

    def list_datasets(self, email):
        with self.connect() as db:
            rows = db.execute(
                'SELECT id, filename, created_at FROM ('
                'SELECT id, filename, created_at, ROW_NUMBER() OVER ('
                'PARTITION BY filename, content ORDER BY created_at DESC, id DESC) AS copy_number '
                'FROM datasets WHERE email = ?) WHERE copy_number = 1 ORDER BY created_at DESC',
                (email,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_dataset(self, email, dataset_id):
        with self.connect() as db:
            row = db.execute(
                'SELECT id, filename, content, created_at FROM datasets WHERE id = ? AND email = ?',
                (dataset_id, email),
            ).fetchone()
        return dict(row) if row else None

    def delete_dataset(self, email, dataset_id):
        with self.connect() as db:
            db.execute(
                'DELETE FROM chat_messages WHERE email = ? AND dataset_id = ?',
                (email, dataset_id),
            )
            deleted = db.execute(
                'DELETE FROM datasets WHERE id = ? AND email = ?',
                (dataset_id, email),
            ).rowcount
        return deleted > 0

    def delete_all_datasets(self, email):
        with self.connect() as db:
            db.execute('DELETE FROM chat_messages WHERE email = ?', (email,))
            db.execute('DELETE FROM conversations WHERE email = ?', (email,))
            return db.execute('DELETE FROM datasets WHERE email = ?', (email,)).rowcount

    def add_message(self, email, dataset_id, role, content):
        import time
        message_id = uuid.uuid4().hex
        with self.connect() as db:
            db.execute(
                'INSERT INTO chat_messages(id, email, dataset_id, role, content, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (message_id, email, dataset_id, role, content, time.time()),
            )
        return message_id

    def list_messages(self, email, dataset_id=None):
        with self.connect() as db:
            if dataset_id:
                rows = db.execute(
                    'SELECT id, dataset_id, role, content, created_at FROM chat_messages '
                    'WHERE email = ? AND dataset_id = ? ORDER BY created_at ASC',
                    (email, dataset_id),
                ).fetchall()
            else:
                rows = db.execute(
                    'SELECT id, dataset_id, role, content, created_at FROM chat_messages '
                    'WHERE email = ? AND dataset_id IS NULL ORDER BY created_at ASC',
                    (email,),
                ).fetchall()
        return [dict(row) for row in rows]
