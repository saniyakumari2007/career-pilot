# CAREER PILOT — Backup & Recovery Guide

## Local SQLite Backups
- Create and verify a backup from **Settings -> Backups & System Health** or Python:
  ```python
  from app.services.backup_service import create_verified_backup
  create_verified_backup(label="manual")
  ```
- Backups are stored in gitignored `data/backups/`, verified via `PRAGMA integrity_check`, and pruned to `BACKUP_RETENTION_COUNT=7`.

## Restoring SQLite
```python
from pathlib import Path
from app.services.backup_service import restore_sqlite_backup
restore_sqlite_backup(Path("data/backups/career_pilot_manual_....db"), Path("data/career_pilot.db"))
```

## Production PostgreSQL Backups
Use `pg_dump` / `pg_restore` against the `postgres` Docker volume:
```bash
docker compose exec postgres pg_dump -U career_pilot career_pilot > backup.sql
```
