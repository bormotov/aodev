---
name: database-migration
description: Plan, implement and verify an aodev SQLite schema upgrade for the Python session or memory database, including preservation and rollback notes.
---

# Upgrade aodev storage

1. Read [store rules](../../../py/packages/store/AGENTS.md) and
   [recovery notes](../../../docs/storage-migrations.md). Identify the affected database.
   Under `py/packages/store/src/aodev_store/`, inspect `sqlite.py` for sessions or
   `memory_sqlite.py` for memory. Derive the next version from the current code.
2. Define what old rows should mean after upgrade, including nulls, ownership, ordering
   and foreign keys. Keep SQLite details out of core protocols. Check the relevant
   OpenSpec change and contract before changing observable behaviour.
3. Extend the existing ordered upgrade path and version constant. Preserve verified,
   WAL-consistent pre-upgrade backups. Never overwrite a backup. Keep version advancement
   consistent with committed changes and preserve rejection of newer schemas.
4. Test on disposable databases. Exercise fresh creation, upgrade from populated prior
   versions, reopen without reapplying, and failure or retry with an existing backup.
   Verify migrated values and constraints, backup contents and version, and refusal
   of an unsupported newer database. Check multi-version upgrades when paths differ.
5. Run `uv run pytest py/packages/store/tests` and the applicable root checks.
   Record backfill assumptions, original-version backup, matching code and effects
   outside this database in the recovery notes. Rebuild and check documentation memory.
   Actual restoration of user data is a separate operation.
