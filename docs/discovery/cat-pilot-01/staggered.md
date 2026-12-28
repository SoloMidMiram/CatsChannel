# CAT-PILOT-01 | Nine-creator discovery schedule

The owner selected **four hours per creator**, with nine different start offsets.
This is the disabled `nine_creator_discovery` draft in [plan.json](plan.json).
The two-creator historical rehearsal and publication limits are independent.

## Public channel checks and dry run

On 2026-12-28 UTC the operator matched all nine stable IDs to the handles on
YouTube's public indexed channel pages. Each creator link below points to that
identity evidence. Channel names are display data. Schedule by the exact UC
identifier. The official Chef Cat ChangAn profile lists the numeric suffix
shown below. The earlier label alone is ambiguous. Handle resolution here is
public identity evidence only. Revalidate ownership and permissions before any
live activation.

Times assume a virtual 00:00 UTC start. Completed means an offline scanner
report for the matching database watchlist entry. All video observations were
synthetic. No YouTube listing or Telegram client participated in the dry run.

| Creator | Channel ID | First UTC | Last UTC | Completed |
| --- | --- | ---: | ---: | ---: |
| [@ThatLittlePuff](https://www.youtube.com/channel/UClFN9LShD_Pv0wnSeUKbUZw) | `UClFN9LShD_Pv0wnSeUKbUZw` | 00:00:00 | 20:00:00 | 6/6 |
| [@OscarsFunnyWorld](https://www.youtube.com/channel/UCwmGHKwW6AE_NBQ3CNcO9-A) | `UCwmGHKwW6AE_NBQ3CNcO9-A` | 00:26:40 | 20:26:40 | 6/6 |
| [@ChefCatChangAn666](https://www.youtube.com/channel/UCv5R_Lzpu-4PopdHiDaH7-A) | `UCv5R_Lzpu-4PopdHiDaH7-A` | 00:53:20 | 20:53:20 | 6/6 |
| [@Kittisaurus](https://www.youtube.com/channel/UCwcsDWGip6vtiZyCnvDoClQ) | `UCwcsDWGip6vtiZyCnvDoClQ` | 01:20:00 | 21:20:00 | 6/6 |
| [@OwlKitty](https://www.youtube.com/channel/UCpLQXR116cLVUa1LRY8KS4w) | `UCpLQXR116cLVUa1LRY8KS4w` | 01:46:40 | 21:46:40 | 6/6 |
| [@waltersanti](https://www.youtube.com/channel/UC8P4HIRzjjnxU-MQX0QHLUw) | `UC8P4HIRzjjnxU-MQX0QHLUw` | 02:13:20 | 22:13:20 | 6/6 |
| [@KittyCatsHub](https://www.youtube.com/channel/UCF1Rpn0RGyQ3sceOurMBqPA) | `UCF1Rpn0RGyQ3sceOurMBqPA` | 02:40:00 | 22:40:00 | 6/6 |
| [@wildcatlife0](https://www.youtube.com/channel/UCXUuoIv6vtfjGU3KvBK2qyw) | `UCXUuoIv6vtfjGU3KvBK2qyw` | 03:06:40 | 23:06:40 | 6/6 |
| [@Hosico_cat](https://www.youtube.com/channel/UCTCOnxnWsjYiFByBqTJbLOw) | `UCTCOnxnWsjYiFByBqTJbLOw` | 03:33:20 | 23:33:20 | 6/6 |

Add the offsets to each cycle start in UTC. For a midnight start, Hosico Cat
is due at 03:33:20, followed by That Little Puff at 04:00. The same 1,600-second
gap applies at midnight. A 24-hour window contains 54 planned checks, six per
creator. The last starts at T + 23:33:20. The deadline at T + 24 hours is exclusive.

Use a single worker. On a missed or occupied slot, record a skip and preserve
the next slot's original time. Never replay a batch after downtime. Every nine
slots share one cycle budget. Creator checks do not reset publication quotas.
Network, acquisition and publication authorization remain closed.

Preview all relative offsets without a database, network call or timer:

```bash
.venv/bin/python -B -m tools.cat_pilot_01 --preview-nine
```

Execute every slot now using an in-memory SQLite fixture and virtual UTC clock:

```bash
env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python -B -m tools.cat_pilot_01 --dry-run-nine
```

[All 54 dispatch receipts](nine-creator-dry-run.json) were checked against the
scan ledger. Each scan examined 20 synthetic fixture entries, so 1,080 examinations
produced 180 distinct fixture keys. Counts describe scanner behavior only.
The dry run had no network, acquisition, review or publishing adapter.

The staggered scheduler dispatches through the targeted scanner. It accepts a
single caller-driven clock, skips expired and occupied slots, and consumes at
most one active creator per tick. The original bulk scheduler retains its own
semantics. The in-memory cursor and busy guard are local to one instance.
Under #21 persist the cursor and skipped-slot receipts, fence host ownership,
and qualify process restart and in-flight hard cutoff before live activation.
The dry run does not install a timer or touch the production watchlist.
