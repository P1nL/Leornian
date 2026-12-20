from pathlib import Path

import psycopg

from leornian.platform.config import Settings


def migrate(database_url: str, directory: Path | None = None) -> None:
    project_migrations = directory is None
    directory = directory or Path(__file__).parents[3] / "migrations"
    with psycopg.connect(database_url) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(710103001)")
        connection.execute("CREATE SCHEMA IF NOT EXISTS platform")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS platform.schema_migrations "
            "(version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        # A database can retain its volume while the PostgreSQL 15 image gains pgvector.
        # Only the migration entry point may activate it, under the same advisory lock.
        if project_migrations and connection.execute(
            "SELECT 1 FROM pg_available_extensions e JOIN pg_roles r ON r.rolname=current_user "
            "WHERE e.name='vector' AND e.installed_version IS NULL AND r.rolsuper "
            "AND EXISTS (SELECT FROM platform.schema_migrations WHERE version='0102') "
            "AND to_regclass('knowledge.material_chunks') IS NOT NULL"
        ).fetchone():
            connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        for source in sorted(directory.glob("[0-9][0-9][0-9][0-9]_*.sql")):
            version = source.name.split("_", 1)[0]
            if connection.execute(
                "SELECT 1 FROM platform.schema_migrations WHERE version = %s", (version,)
            ).fetchone():
                if project_migrations and version == "0114":
                    # The extension can be enabled after the original stock-PG migration.
                    connection.execute(source.read_text(encoding="utf-8"))
                continue
            connection.execute(source.read_text(encoding="utf-8"))
            connection.execute(
                "INSERT INTO platform.schema_migrations(version) VALUES (%s)", (version,)
            )


def main() -> None:
    migrate(Settings().database_url)
    print("Leornian migrations applied.")


if __name__ == "__main__":
    main()
