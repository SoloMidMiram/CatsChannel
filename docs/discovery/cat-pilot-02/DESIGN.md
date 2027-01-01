> **Archived proposal.** Superseded for CAT-PILOT-02. Use the [owner runbook](RUNBOOK.md) and [current scope](CLEARANCE.md).

# CAT-PILOT-02 · measurement contract

## Clock and ownership

The 24-hour executable uses the PR #64 stable IDs in their original order.
The data model fixes T as an authorized UTC epoch second. A single process and
an exclusive advisory file lock protect one private local Linux directory. Its
first activation seals the license packet and plan digest and reserves all 216
UTC checks. All state, including all pending attempts, lives in a dedicated
SQLite file with full synchronous commits. The worker never imports the
application or reads a configured database. Fresh starts require exclusive
creation. Resume requires the original authorization, source and manifest.
The preflight reads local system state and the public roster only.

For slot i in [0,216), the source index is i modulo 9. Due UTC is T + 400i.
Each creator appears once per hour across 24 passes. The last slot is T + 86,000 s.
An individual slot expires after 120 seconds. Entries outside grace are
durably recorded as missed. A late restart skips the backlog and leaves the
next original due time intact. The global hard boundary is T + 86,400 s.
Dispatch needs more than sixteen seconds remaining in both windows. The
worker rechecks UTC at reservation and inside the transport. Expired windows,
a backwards checkpoint, a wall-clock jump, lost clock synchronization,
low disk, an invalid permission record or STOP fence new access. Clock guards
depend on the host. A stopped service requires explicit operator action.

SQLite records one pending attempt before sending. Interruption before this
reservation consumes that check. Interruption with unknown external outcome
latches reconciliation and retains the charge. An accepted page and its
attempt receipt share one transaction. A process killed between that commit
and sampling can leave resources unknown. The operator must preserve any
unresolved state. No second user, network filesystem, alternate state path,
duplicate activation, production database or old backup is supported.

## Request envelope

- Maximum 216 calls. Each check gets one page of up to 30 rows, including
  repeated listings. The absolute upper bound is 6,480 page positions.
  The provider budget uses attempts. Check actual provider quota separately.
- Verified HTTPS, fixed path, no redirects, 10 s client timeout and Linux 15 s
  request alarm. Stop on an oversized body (128 KiB + one overflow byte).
  Zero acquisition, payment, Telegram, webhook, downloader or transcoding paths.
- A throttle pauses the entire worker for at least an hour or the longer
  Retry-After. A malformed Retry-After yields a full day. Persist next permitted
  time, retaining skipped slots. Never retry a 429 in its slot. A 404 is a
  separately reported unavailable source. Quota exhaustion, credentials,
  TLS, ambiguous ownership, conflicting publication evidence, unexpected
  routing, unsafe schema and other denials stop acquisition.
- A transient 5xx waits at least 15 seconds. Transport/timeouts use 30 seconds.
  Persist any longer provider wait across other slots. No retry.
  Three consecutive started checks ending with
  transient provider failures stop the run. There is no catch-up polling.

## Reading the reports

The creator table and JSON give slot coverage and missingness, page counts and page truncation, age at first sighting, sorted viability
and outcome distributions. The raw local video ledger stays private.
Each export uses integer slot positions to join checks, attempts and samples.
A scheduled check with no reserved call must never be treated as an empty page.
Attempt zero is the only allowed call. Pending calls
include uncertain consumption. Payload length covers a returned body, including a
bounded partial read on oversize. Provider transport bytes, service IP counters,
and shared host counters have different scopes. Use the private SQL ledger only
within the read window and purge it alongside exports.

The decision after a real run requires an independent human comparison to an
authorized reference sample including missing items, region effects, ownership
and true Shorts membership. Simulated reliability cannot substitute for that comparison.
Qualification measures 24-hour occurrence and endpoint behavior. Infrequent sources
need a separate approved window before declaring them inactive.

## Qualification limits

No live provider identification, credential transmission, backoff response,
systemd behavior under a real worker, cloud quota or 24-hour stability result
is asserted. Independent expiry enforcement, physical access controls, secure
removal and clock validation must be demonstrated by the operator. SQLite
secure deletion alone cannot erase snapshots. The stop file leaves an in-flight
request bounded by its timeout. For urgent revocation cut egress, close the
service and destroy the private data as specified in the operator procedure.
