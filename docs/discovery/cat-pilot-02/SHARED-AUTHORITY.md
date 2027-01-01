# Shared publication authority cutover candidate

## Shared-authority source candidate

The current source requires migration 0011 and an independently reconciled production
database. The former isolated ledger is read only as historical evidence; roster
submissions and intents use the existing application database. The roster currently
stops after creating a proposal: it cannot approve or send it, and an approval handoff
to shared review has not yet been implemented. A stable owner-window digest identifies a pilot scope.
The runtime refuses the old independent writer and requires the owner authorization
file to set `shared_authority_cutover` and `history_reconciled` to true. These fields
are assertions, not proof of reconciliation or permission to operate.

For an eventual separately authorized cutover, stop all writers, create and verify
consistent backups of both databases, upgrade an authority **copy** to migration 0011,
then run the copy-only tool with the operator-reviewed authorization file and its
SHA-256 digest:

```sh
python -m tools.roster.migrate_publications --pilot-copy "$PILOT_COPY" \
  --authority-copy "$AUTHORITY_COPY" --output "$OUTPUT_COPY" \
  --authorization "$AUTHORIZATION_FILE" --approval-sha256 "$APPROVAL_DIGEST" \
  --capacity 9
```

The output must not already exist. Re-run against that output as the authority copy
with a different output path to check idempotence; inspect the inventory and receipts
independently, verify creator parents and capacity, and retain the original backups.
The tool refuses ambiguous inputs and never approves cutover. The current production
history retains unclassified `legacy` capacity; finite production limits require its
explicit reconciliation. Central pilot authorization enforcement, PostgreSQL and
hosted CI remain unqualified. A live swap, restart and publication each require the
owner's separate authorization. The earlier live-run instructions below are historical
until this cutover is independently reviewed and approved.
