# CAT-PILOT-02 launch checklist

- [ ] Owner selects metadata only and reviews [operating risks](CLEARANCE.md).
- [ ] Verify reviewed SHA, trusted installation, private encrypted storage, UTC sync,
      restricted key and egress, quota, service resource controls and deletion timer.
- [ ] Rehearse STOP, credential removal, recovery, purge and restore suppression.
- [ ] Choose exact UTC second T. Confirm exclusive cutoff T+86400 and deletion
      by T+172800. Install the owner plan and run local preflight as the service UID.
- [ ] Only after READY and explicit owner action, use the [bounded unit](RUNBOOK.md).
      Verify first lookup at T+120 s. Inspect each subsequent hourly ledger,
      response status, missed slots, latency, memory, swap, disk and request budget.
- [ ] Confirm stop reason, attempted routes, unresolved reservations, private
      reports, API key revocation and purge. Record a sanitized deletion receipt.

Each of nine channels receives slot i at T+400i, i=0…8, repeated hourly for
24 hours. An unresolved channel uses its next eligible slot to resolve uploads.
A clean run uses nine lookup requests and 207 first pages, 23 per channel.
No pagination or retries within a slot. The prior day fixture assumed 216
playlist reads. See [the original evidence](day/results.json) for its narrower value.
A successful fixture cannot establish real network behavior or host endurance.
