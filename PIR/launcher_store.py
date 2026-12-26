"""Router and Codex settings that can run without a PIR library."""
from contextlib import closing, contextmanager
import os
import sqlite3


class LauncherStore:
    standalone=True

    def __init__(self, directory):
        self.path=directory/'launcher.sqlite3'
        directory.mkdir(parents=True,exist_ok=True)
        with self.connect(True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT)')

    @contextmanager
    def connect(self,write=False):
        with closing(sqlite3.connect(self.path,timeout=8)) as db, db:
            db.row_factory=sqlite3.Row
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db


def open_store(path,standalone=False):
    from vault import Vault
    if not standalone and path.is_file():
        try:
            store=Vault(path)
        except (sqlite3.Error,OSError,ValueError):
            print('PIR library unavailable. Starting in standalone mode.')
        else:
            return store
    os.environ['PIR_STANDALONE']='1'
    return LauncherStore(path.parent)
