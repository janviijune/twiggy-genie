import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from dotenv import load_dotenv
from fastapi import HTTPException
from psycopg.rows import dict_row

load_dotenv()
Database = psycopg.Connection[dict[str, Any]]


def connect(database_url: str) -> Database:
    return psycopg.connect(
        database_url, row_factory=dict_row, connect_timeout=5, prepare_threshold=None
    )


@contextmanager
def database_session() -> Iterator[Database]:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise HTTPException(503, "The database is not configured.")
    with connect(database_url) as connection:
        yield connection


def get_database() -> Iterator[Database]:
    with database_session() as connection:
        yield connection
