# Public Mirror Sanitization Notice

This branch contains a sanitized public copy of the monitoring research workspace.

The following values were replaced before publication:

- Private infrastructure IPv4 addresses were replaced with RFC 5737 documentation addresses.
- Private Grafana domains and root URLs were replaced with `grafana.example.invalid`.
- A cloud instance identifier was replaced with a placeholder identifier.
- The default Grafana admin password was replaced with `CHANGE_ME`.

The following items were excluded:

- `.env` and credential-bearing files.
- AWS CLI installation files and archives.
- Large local archives, lock files, and generated staging backups.
- Local screenshots and Word working copies, except the final CCTO manuscript DOCX.

Where sanitization changed a file referenced by a checksum manifest, that manifest was updated to describe the sanitized copy. The final CCTO journal manifest continues to verify all 12 published outputs.
