from __future__ import annotations

import hashlib
from pathlib import Path

from quantagent.research.database import ResearchRepository


class MigrationError(RuntimeError):
    pass


MIGRATION_DIRECTORY = Path(__file__).resolve().parents[1] / "sql" / "research_migrations"


def migration_checksum(directory: Path = MIGRATION_DIRECTORY) -> str:
    payload = b"".join(path.name.encode() + b"\0" + path.read_bytes() for path in sorted(directory.glob("*.sql")))
    return hashlib.sha256(payload).hexdigest()


def apply_migrations(repository: ResearchRepository, directory: Path = MIGRATION_DIRECTORY) -> list[dict]:
    scripts = sorted(directory.glob("*.sql"))
    if not scripts:
        raise MigrationError("migration_resources_missing")
    results = []
    with repository._connect() as connection, connection.cursor() as cursor:
        lock_name = "research_migration_" + hashlib.sha256(repository.settings.database.encode()).hexdigest()[:32]
        cursor.execute("SELECT GET_LOCK(%s, 5) AS acquired", (lock_name,))
        if not cursor.fetchone()["acquired"]:
            raise MigrationError("migration_lock_unavailable")
        try:
            cursor.execute("""CREATE TABLE IF NOT EXISTS research_schema_migrations (
                version VARCHAR(120) NOT NULL PRIMARY KEY,
                checksum CHAR(64) NOT NULL,
                status VARCHAR(16) NOT NULL,
                completed_steps INT NOT NULL DEFAULT 0,
                last_error VARCHAR(120) NULL,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
            connection.commit()
            for path in scripts:
                sql = path.read_text(encoding="utf-8")
                checksum = hashlib.sha256(path.read_bytes()).hexdigest()
                cursor.execute("SELECT * FROM research_schema_migrations WHERE version=%s", (path.name,))
                previous = cursor.fetchone()
                if previous and previous["checksum"] != checksum:
                    raise MigrationError(f"migration_checksum_conflict:{path.name}")
                if previous and previous["status"] == "applied":
                    results.append({"version": path.name, "status": "already_applied"})
                    continue
                statements = [statement.strip() for statement in sql.split(";") if statement.strip()]
                completed = previous["completed_steps"] if previous else 0
                cursor.execute("""INSERT INTO research_schema_migrations(version,checksum,status,completed_steps)
                    VALUES (%s,%s,'applying',%s) ON DUPLICATE KEY UPDATE status='applying',last_error=NULL""",
                               (path.name, checksum, completed))
                connection.commit()
                try:
                    for step, statement in enumerate(statements, 1):
                        if step <= completed:
                            continue
                        cursor.execute(statement)
                        cursor.execute("UPDATE research_schema_migrations SET completed_steps=%s WHERE version=%s", (step, path.name))
                        connection.commit()
                    cursor.execute("UPDATE research_schema_migrations SET status='applied',last_error=NULL WHERE version=%s", (path.name,))
                    connection.commit()
                    results.append({"version": path.name, "status": "applied"})
                except Exception as exc:
                    connection.rollback()
                    cursor.execute("UPDATE research_schema_migrations SET status='failed',last_error=%s WHERE version=%s",
                                   (type(exc).__name__, path.name))
                    connection.commit()
                    raise MigrationError(f"migration_failed:{path.name}:completed_steps={step - 1}:{type(exc).__name__}") from exc
        finally:
            cursor.execute("SELECT RELEASE_LOCK(%s)", (lock_name,))
    return results


def schema_ready(repository: ResearchRepository, *, through_version: str = "001_history_quality.sql") -> bool:
    scripts = sorted(path for path in MIGRATION_DIRECTORY.glob("*.sql") if path.name <= through_version)
    if not scripts or scripts[-1].name != through_version:
        return False
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT version,checksum,status FROM research_schema_migrations")
        applied = {row["version"]: row for row in cursor.fetchall()}
        for path in scripts:
            row = applied.get(path.name)
            if not row or row["status"] != "applied" or row["checksum"] != hashlib.sha256(path.read_bytes()).hexdigest():
                return False
        for table in ("research_instruments", "research_data_batches", "research_daily_bars"):
            cursor.execute(f"SELECT 1 FROM {table} LIMIT 0")
    return True
