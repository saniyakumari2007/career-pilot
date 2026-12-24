"""Database backup, integrity verification, retention, and restoration service (Milestone 10)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config.settings import Settings, get_settings
from app.database.migrations import backup_sqlite_database
from app.database.session import dispose_engines


def _sqlite_path_from_url(database_url: str) -> Path | None:
    if not database_url.startswith("sqlite:///"):
        return None
    raw = database_url[len("sqlite:///") :]
    return Path(raw)


def verify_sqlite_integrity(db_path: Path) -> bool:
    """Run PRAGMA integrity_check on a SQLite file and return True iff 'ok'."""
    if not db_path.exists():
        return False
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute("PRAGMA integrity_check;").fetchall()
        return rows == [("ok",)]
    finally:
        conn.close()


def create_verified_backup(
    *,
    settings: Settings | None = None,
    backup_dir: Path | None = None,
    label: str = "manual",
) -> dict[str, Any]:
    """Create a timestamped SQLite backup, verify its integrity, and prune old backups."""
    cfg = settings or get_settings()
    src_path = _sqlite_path_from_url(cfg.database_url)
    if src_path is None:
        raise NotImplementedError(
            "Automated SQLite backup applies to SQLite URLs. Use pg_dump for PostgreSQL deployments."
        )
    if not src_path.exists():
        raise FileNotFoundError(f"Source database does not exist: {src_path}")

    dest_dir = backup_dir or (cfg.data_dir / "backups")
    dest_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_label = "".join(c for c in label if c.isalnum() or c in "-_")[:24] or "backup"
    dest_path = dest_dir / f"career_pilot_{safe_label}_{ts}.db"

    backup_sqlite_database(src_path, dest_path)
    ok = verify_sqlite_integrity(dest_path)
    if not ok:
        dest_path.unlink(missing_ok=True)
        raise RuntimeError("Backup failed PRAGMA integrity_check and was removed.")

    pruned = prune_old_backups(dest_dir, keep=cfg.backup_retention_count)
    return {
        "backup_path": str(dest_path),
        "size_bytes": dest_path.stat().st_size,
        "integrity_ok": ok,
        "pruned_count": pruned,
    }


def list_backups(backup_dir: Path | None = None, *, settings: Settings | None = None) -> list[Path]:
    cfg = settings or get_settings()
    target = backup_dir or (cfg.data_dir / "backups")
    if not target.exists():
        return []
    return sorted(target.glob("career_pilot_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)


def prune_old_backups(backup_dir: Path, *, keep: int = 7) -> int:
    files = sorted(backup_dir.glob("career_pilot_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    removed = 0
    for old in files[max(1, keep) :]:
        old.unlink(missing_ok=True)
        removed += 1
    return removed


def restore_sqlite_backup(backup_path: Path, target_db_path: Path) -> bool:
    """Verify backup integrity and restore it cleanly to target_db_path."""
    if not verify_sqlite_integrity(backup_path):
        raise ValueError(f"Backup file '{backup_path}' failed integrity check; aborting restore.")
    dispose_engines()
    target_db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_sqlite_database(backup_path, target_db_path)
    return verify_sqlite_integrity(target_db_path)
