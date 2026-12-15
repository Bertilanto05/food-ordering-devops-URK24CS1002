import sqlite3
from contextlib import contextmanager
from pathlib import Path


def connect_database(database_path):
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


@contextmanager
def transaction(database_path):
    connection = connect_database(database_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()
