import sqlite3
import base64
from pathlib import Path

class PasswordManager:
    def __init__(self, profile_dir: Path):
        self.db_path = profile_dir / "passwords.db"
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS passwords (
                    host TEXT PRIMARY KEY,
                    username TEXT,
                    password TEXT
                )
            ''')
            conn.commit()

    def _encrypt(self, text: str) -> str:
        # Simple base64 encoding for MVP. In a real product this would use AES-GCM or OS Keyring.
        return base64.b64encode(text.encode('utf-8')).decode('utf-8')

    def _decrypt(self, text: str) -> str:
        try:
            return base64.b64decode(text.encode('utf-8')).decode('utf-8')
        except Exception:
            return ""

    def save_password(self, host: str, username: str, password: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('''
                INSERT OR REPLACE INTO passwords (host, username, password)
                VALUES (?, ?, ?)
            ''', (host, username, self._encrypt(password)))
            conn.commit()

    def get_password(self, host: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute('SELECT username, password FROM passwords WHERE host = ?', (host,))
            row = cursor.fetchone()
            if row:
                return row[0], self._decrypt(row[1])
            return None, None

    def get_all_passwords(self):
        result = []
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute('SELECT host, username, password FROM passwords')
            for row in cursor.fetchall():
                result.append({
                    "host": row[0],
                    "username": row[1],
                    "password": self._decrypt(row[2])
                })
        return result

    def delete_password(self, host: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('DELETE FROM passwords WHERE host = ?', (host,))
            conn.commit()
