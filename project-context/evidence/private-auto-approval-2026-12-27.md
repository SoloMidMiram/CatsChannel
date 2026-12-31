# Owner testing switch for approval, 2026-12-27 UTC

The owner requested an approval bypass for testing with future admin IDs in mind.
The opt-in setting is TELEGRAM_AUTO_APPROVE. An optional positive-integer JSON
list TELEGRAM_AUTO_APPROVE_IDS restricts eligibility within existing admin access.
Private pilot isolation, automatic links and automatic review are prerequisites.
The existing manual review card flow remains the default. Only newly created
automatic Telegram submissions qualify. Existing reviews retain their decisions.

The authenticated private handoff binds the reviewer to the actor. A guarded update
claims the review before the existing publication method runs. The reviewer, UTC time
and auto_approve action are durable. No callback or review message is synthesized.

The offline focused run covered the dispatcher, native media, relayed links, reply
targets, duplicate enqueue, rejection, isolation and publication. 154 passed and
73 skipped. No live auto-approval, service restart or production posting was performed
for this change. Operational activation and integration are separate owner decisions.
