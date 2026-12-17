import sqlite3
from pathlib import Path


class Database:
    def __init__(self, path: str):
        self.path = Path(path)
        self._setup()

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _setup(self):
        with self.connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS whitelist (
                    discord_id INTEGER PRIMARY KEY
                );
                CREATE TABLE IF NOT EXISTS blacklist (
                    roblox_id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    added_by INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tagged_users (
                    roblox_id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL,
                    role_id INTEGER NOT NULL,
                    role_name TEXT NOT NULL,
                    assigned_by INTEGER NOT NULL
                );
            """)

    def add_whitelist(self, discord_id: int):
        with self.connect() as con:
            con.execute("INSERT OR IGNORE INTO whitelist VALUES (?)", (discord_id,))

    def remove_whitelist(self, discord_id: int):
        with self.connect() as con:
            con.execute("DELETE FROM whitelist WHERE discord_id = ?", (discord_id,))

    def is_whitelisted(self, discord_id: int) -> bool:
        with self.connect() as con:
            return con.execute(
                "SELECT 1 FROM whitelist WHERE discord_id = ?", (discord_id,)
            ).fetchone() is not None

    def whitelisted_ids(self):
        with self.connect() as con:
            return [int(row["discord_id"]) for row in con.execute(
                "SELECT discord_id FROM whitelist ORDER BY discord_id"
            ).fetchall()]

    def add_blacklist(self, roblox_id: int, username: str, reason: str, added_by: int):
        with self.connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO blacklist VALUES (?, ?, ?, ?)",
                (roblox_id, username, reason, added_by),
            )

    def remove_blacklist(self, roblox_id: int) -> bool:
        with self.connect() as con:
            cur = con.execute("DELETE FROM blacklist WHERE roblox_id = ?", (roblox_id,))
            return cur.rowcount > 0

    def is_blacklisted(self, roblox_id: int) -> bool:
        with self.connect() as con:
            return con.execute(
                "SELECT 1 FROM blacklist WHERE roblox_id = ?", (roblox_id,)
            ).fetchone() is not None

    def track_tag(self, roblox_id: int, username: str, role_id: int, role_name: str, assigned_by: int):
        with self.connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO tagged_users VALUES (?, ?, ?, ?, ?)",
                (roblox_id, username, role_id, role_name, assigned_by),
            )

    def untrack_tag(self, roblox_id: int):
        with self.connect() as con:
            con.execute("DELETE FROM tagged_users WHERE roblox_id = ?", (roblox_id,))
