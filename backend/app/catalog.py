import argparse
import hashlib
import io
import json
import os
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from psycopg import sql

from backend.app.database import Database, connect

DATASET_URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
DATASET_SHA256 = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"
MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"

RESTAURANT_FIELDS = (
    "id", "name", "city", "cuisine", "description", "lat", "lng", "rating",
    "open_hours", "is_open", "price_band",
)
DISH_FIELDS = (
    "id", "restaurant_id", "name", "veg_type", "jain_friendly", "spice_level",
    "allergens", "price", "prep_minutes", "rating",
)


def read_catalog(archive: Path | None) -> tuple[list[dict], list[dict]]:
    if archive is None:
        with urlopen(DATASET_URL, timeout=30) as response:
            content = response.read(1_000_000)
    else:
        content = archive.read_bytes()

    if hashlib.sha256(content).hexdigest() != DATASET_SHA256:
        raise ValueError("The archive does not match the official Twiggy Genie v1 dataset.")
    with ZipFile(io.BytesIO(content)) as dataset:
        restaurants = json.loads(dataset.read("twiggy_genie_v1/restaurants.json"))
        dishes = json.loads(dataset.read("twiggy_genie_v1/dishes.json"))
    return restaurants, dishes


def upsert(connection: Database, table: str, fields: tuple[str, ...], rows: list[dict]) -> None:
    columns = [sql.Identifier(field) for field in fields]
    updates = [
        sql.SQL("{} = EXCLUDED.{}").format(column, column) for column in columns[1:]
    ]
    query = sql.SQL(
        "INSERT INTO {} ({}) VALUES ({}) ON CONFLICT (id) DO UPDATE SET {}"
    ).format(
        sql.Identifier(table),
        sql.SQL(", ").join(columns),
        sql.SQL(", ").join(sql.Placeholder() for _ in fields),
        sql.SQL(", ").join(updates),
    )
    with connection.cursor() as cursor:
        cursor.executemany(query, [tuple(row[field] for field in fields) for row in rows])


def initialize_database(
    database_url: str, archive: Path | None = None, *, reseed: bool = False
) -> None:
    with connect(database_url) as connection:
        # Keep two app instances from migrating or importing at the same time.
        connection.execute("SELECT pg_advisory_xact_lock(814029)")
        connection.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                filename text PRIMARY KEY
            )"""
        )
        applied = {
            row["filename"] for row in connection.execute("SELECT filename FROM schema_migrations")
        }
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            if migration.name not in applied:
                connection.execute(migration.read_text())
                connection.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)", (migration.name,)
                )

        connection.execute(
            """CREATE TABLE IF NOT EXISTS catalog_imports (
                sha256 text PRIMARY KEY
            )"""
        )
        imported = connection.execute(
            "SELECT 1 FROM catalog_imports WHERE sha256 = %s", (DATASET_SHA256,)
        ).fetchone()
        if imported and not reseed:
            return

        restaurants, dishes = read_catalog(archive)
        upsert(connection, "restaurants", RESTAURANT_FIELDS, restaurants)
        upsert(connection, "dishes", DISH_FIELDS, dishes)
        connection.execute(
            "INSERT INTO catalog_imports (sha256) VALUES (%s) ON CONFLICT DO NOTHING",
            (DATASET_SHA256,),
        )
        print(f"Imported {len(restaurants)} restaurants and {len(dishes)} dishes.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate Postgres and seed the Twiggy catalog.")
    parser.add_argument("--archive", type=Path, help="Use a downloaded official v1 ZIP.")
    args = parser.parse_args()
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        parser.error("Set DATABASE_URL before seeding.")
    initialize_database(database_url, args.archive, reseed=True)


if __name__ == "__main__":
    main()
