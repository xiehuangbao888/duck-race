"""Durable, server-authoritative finish records for the fixed 5 m race."""
from contextlib import contextmanager
import math
import sqlite3
import time
from pathlib import Path

class RecordBook:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS finishes (
                id INTEGER PRIMARY KEY, race_id TEXT NOT NULL, player_id TEXT NOT NULL,
                name TEXT NOT NULL, model TEXT, finish REAL NOT NULL,
                recorded_at_ns INTEGER NOT NULL, UNIQUE(race_id, player_id))''')
    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()
    def add(self, race_id, player):
        finish = player.get('finish')
        if player.get('status') != 'finished' or not isinstance(finish, (int, float)) or not math.isfinite(finish) or not 0 < finish <= 60:
            return False
        with self.connect() as db:
            cursor = db.execute('INSERT OR IGNORE INTO finishes (race_id,player_id,name,model,finish,recorded_at_ns) VALUES (?,?,?,?,?,?)',
                (race_id,player['id'],player['name'],player.get('model'),finish,time.time_ns()))
            return cursor.rowcount == 1
    def top(self, limit=6):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute('SELECT name,model,finish,recorded_at_ns FROM finishes ORDER BY finish ASC, id ASC LIMIT ?', (limit,))]
