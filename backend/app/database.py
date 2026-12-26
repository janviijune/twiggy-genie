import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from dotenv import load_dotenv
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv()
Database = psycopg.Connection[dict[str, Any]]
CONNECT_OPTIONS = {"row_factory": dict_row, "connect_timeout": 5, "prepare_threshold": None}
pool: ConnectionPool | None = None


def connect(database_url: str) -> Database:
    return psycopg.connect(database_url, **CONNECT_OPTIONS)


def start_pool(database_url: str) -> None:
    global pool
    new_pool = ConnectionPool(
        conninfo=database_url, kwargs=CONNECT_OPTIONS, min_size=1, max_size=8, open=False,
    )
    try:
        new_pool.open(wait=True, timeout=10)
    except Exception:
        new_pool.close()
        raise
    pool = new_pool


def stop_pool() -> None:
    global pool
    if pool is not None:
        pool.close()
        pool = None


@contextmanager
def database_session() -> Iterator[Database]:
    if pool is not None:
        with pool.connection() as connection:
            yield connection
        return
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise HTTPException(503, "The database is not configured.")
    with connect(database_url) as connection:
        yield connection


def get_database() -> Iterator[Database]:
    with database_session() as connection:
        yield connection
