# Python storage

- Session storage conventions: the `SessionStore` protocol in `aodev-core` is store-agnostic — ids
  and cursors are opaque strings and nothing SQLite-specific may leak through it, because a cluster
  will use a different store. The SQLite schema (in `aodev-store`) is private to the Python
  implementation and is not a compatibility contract with any other implementation. Before rebuilding messages, SQLite writes and verifies a WAL-consistent `<database>.bak-<version>`
  backup; an existing backup is never overwritten. Legacy incompatible fields are discarded, while
  system/unknown roles and orphan tool messages become user messages with their text preserved. To roll
  back, stop the server and restore the backup with its matching older code. Every schema
  change requires an ordered migration (applied at open, tracked via `PRAGMA user_version`) and a
  test; a database newer than the code understands is refused with `StorageError`. Message text is
  never logged above `DEBUG`.

Session and memory databases have independent schema versions and backups.
Use the [migration workflow](../../../.agents/skills/database-migration/SKILL.md)
and update [migration and rollback notes](../../../docs/storage-migrations.md).
Test upgrades on disposable databases. Preserve existing backups and verify them before reuse.
