# Requirements

### REQ-1 Safe migration
Problem: Existing storage lacks a version and rollback.
- AC-1.1 WHEN the maintainer migrates the unversioned record store THEN it SHALL preserve every existing ID and field in a versioned store. Check: compare record contents before and after and repeat the migration.
- AC-1.2 WHEN the migration is rolled back or fails THEN the original store SHALL be restored intact. Check: exercise normal rollback and injected failure.

### REQ-2 Export
Problem: Users cannot export their records.
- AC-2.1 WHEN a user requests CSV export THEN the program SHALL export the stored IDs and names with correct escaping. Check: compare parsed CSV to the record store including commas.

## Limits
Keep current read behavior, no network or production release.
