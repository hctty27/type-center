
# Safety and recovery

- config.json: baseUrl, series, timeoutSeconds, optional project and requester. Install the correct series package from the Web UI. Do not share one project-bound Skill directory between unrelated projects.
- New writes require the server to advertise allocationRequestId. Existing v1.1/v1.2 clients remain accepted; those clients do not gain new recovery guarantees.
- Before writing, the client persists .allocation-pending.json containing the original payload, series and server. The server stores the key and payload hash in the same transaction as allocation. A replay with different payload is rejected. Revoked allocations cannot be replayed as active.
- For UNKNOWN, run recover in the same Skill directory. Do not change config, delete the pending record, generate another ID or edit source before a definitive result. If recovery returns a conflict, investigate original registration before any new allocation.
- ensure performs conservative text lookup, not semantic AI matching; non-identical candidates require review. Database unique symbol constraints prevent concurrent duplicate active symbols. Never revoke a reused record as if it were newly allocated.
- update validates package version, series, required files and archive paths and size, preserves local config, stages a full replacement and restores the previous directory if activation fails. Do not run update concurrently with other Skill commands. If interrupted between directory renames, restore the adjacent .backup-* directory manually.
- No automatic POST retry with a new key. Do not interpret nonzero exit code as permission to use a number.

Write and update commands hold an OS-backed exclusive lock per installed directory. A response lacking the expected series header is not proof of rejection: the pending journal stays until recovery succeeds or the administrator resolves the original record. A successful replay returns the original allocation ID, not a new allocation.
