"""Persistencia local en SQLite: proyectos, configuración e historial."""
import json
import sqlite3
import time
from pathlib import Path

from .paths import app_data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT, artist TEXT, audio_path TEXT,
    created REAL, updated REAL,
    analysis TEXT, chart TEXT, info TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, action TEXT, detail TEXT);
"""


class Database:
    def __init__(self, path=None):
        self.path = Path(path) if path else app_data_dir() / "gh3live.db"
        self.con = sqlite3.connect(str(self.path), check_same_thread=False)
        self.con.executescript(SCHEMA)
        self.con.commit()

    def close(self):
        self.con.close()

    # --- proyectos
    def save_project(self, info: dict, analysis: dict, chart: dict, project_id=None):
        now = time.time()
        args = (info.get("title", ""), info.get("artist", ""), info.get("path", ""), now,
                json.dumps(analysis), json.dumps(chart), json.dumps(info))
        if project_id:
            self.con.execute("UPDATE projects SET title=?, artist=?, audio_path=?, updated=?, analysis=?, chart=?, "
                             "info=? WHERE id=?", args + (project_id,))
        else:
            cur = self.con.execute("INSERT INTO projects (title, artist, audio_path, updated, analysis, chart, info, "
                                   "created) VALUES (?,?,?,?,?,?,?,?)", args + (now,))
            project_id = cur.lastrowid
        self.con.commit()
        self.log("guardar", f"{info.get('artist', '')} - {info.get('title', '')}")
        return project_id

    def list_projects(self):
        cur = self.con.execute("SELECT id, title, artist, audio_path, updated FROM projects ORDER BY updated DESC")
        return [dict(zip(("id", "title", "artist", "audio_path", "updated"), r)) for r in cur.fetchall()]

    def load_project(self, pid):
        r = self.con.execute("SELECT analysis, chart, info FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            return None
        return {"analysis": json.loads(r[0]), "chart": json.loads(r[1]), "info": json.loads(r[2])}

    def delete_project(self, pid):
        self.con.execute("DELETE FROM projects WHERE id=?", (pid,))
        self.con.commit()

    # --- configuración
    def get(self, key, default=None):
        r = self.con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def set(self, key, value):
        self.con.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, json.dumps(value)))
        self.con.commit()

    # --- historial
    def log(self, action, detail=""):
        self.con.execute("INSERT INTO history (ts, action, detail) VALUES (?,?,?)", (time.time(), action, detail))
        self.con.commit()

    def history(self, limit=50):
        cur = self.con.execute("SELECT ts, action, detail FROM history ORDER BY id DESC LIMIT ?", (limit,))
        return cur.fetchall()
