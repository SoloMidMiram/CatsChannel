> **Archived proposal.** Superseded for CAT-PILOT-02. Use the [owner runbook](RUNBOOK.md) and [current scope](CLEARANCE.md).

# CatsChannel · #51 clearance packet for the project owner

24-hour profile. Draft only. No form has been filed. Keep receipts and correspondence private.

## First decision

The ordinary Developer Policies restrict combining API data across unrelated
owners (III.E.2) and creating new metrics (III.E.4.h). Section III.L offers a
limited application path for audited analytics clients. Request written confirmation
of both the audience and the exact derived uses. Approval for a different client,
API enablement, more quota or an acknowledgement of receipt cannot clear this case.

1. Sign in as the responsible owner of the actual Google Cloud project. Under
   project selection, record the numeric project number, exact client name,
   contact, primary website and all other API flows sharing that project.
   Check the Quotas page. Do not start a provider probe to gather evidence.
2. Prepare a publicly accessible privacy-policy URL, terms, homepage and privacy
   screenshots, the exact roster below, a diagram from API to private database to
   reports, and an end-to-end video using the synthetic rehearsal. Show a failed
   gate and stop/purge using disposable synthetic data. Label the demonstration
   synthetic. Include deletion deadlines and who has access. Disclose the broader
   product, how projects are separated and any proposed future use honestly.
3. Read the official application and audit guidance below. In section 1 the
   current choices are an actual quota increase or a requested re-audit.
   If neither describes you, do not claim either. Take the routing question below
   to your existing API Services compliance contact, or ask your Google support
   contact to route it to the API Services team. The project still needs written
   review if the intake form cannot accommodate the case. Public Q&A is not
   an approval route. Do not create a second project or inflate a quota request.
4. Where an applicable audit intake exists, fill in real applicant identity,
   project number and API client access details. In section 5 select Analytics
   & Reporting and indicate the real internal use. Use the derived-metrics
   application and review the amendment with the authorized signer. For the
   worker alone there is no end-user sign-in. Provide the required end-to-end
   screencast in section 6 for an internal-only app without a demo account.
   Include the offline sample UI/report and public policy links requested. If
   irrelevant fields are mandatory, ask for instructions. Do not invent a URL
   or upload workflow, or disclose production secrets.
5. Have the responsible project owner submit the request. Retain submission ID,
   full text and reply privately. If the response only grants quota or refers
   generically to the amendment, ask for a decision on the unanswered points.

## Routing question for an existing support contact

I own YouTube Data API project [numeric project number]. We want to apply for
a limited analytics use case under Developer Policies III.L. Our workload fits
existing quota and we have not been asked for a re-audit [confirm accuracy].
Which official intake should we use to request a compliance review and written
determination on this specific flow without misrepresenting our quota needs?

## Proposed review text

Subject: CAT-PILOT-02 · written determination on nine independent channel sources

I am [legal owner/contact], responsible for [project number, client name, URLs].
We propose a restricted, private, single-operator metadata evaluation. The result
would inform whether to seek a separate, rights-cleared content-delivery pilot.
The channels are independently owned. We do not represent them as one
YouTube-recognized content owner. No creator has been enrolled through OAuth.
Please review this exact comparison and purpose before any live collection.

The candidate is 3c6e1ef9452f567c85454a3950b56aab3220ac50, worker SHA-256 f34ba71035cfa5c754a0bcc08ae074186bd7ed1c12d13efa3ff7ea1cd18f790b.
One VPS worker would run over the fixed UTC interval [T, T + 24 hours).
It would check each of nine channels once per hour. Starts are staggered
400 seconds apart. There are 216 scheduled reads and at most 216 attempts total.
There are no retries or pagination. The page cap is 30 rows, at most 6,480
row positions including duplicates. We request approval for serial comparisons
across owners and observations across 24 checks each. This would inform a later
human decision on whether to seek a separate rights-cleared trial.
No additional quota is sought for these checks [verify all project use].

Method: GET www.googleapis.com/youtube/v3/playlistItems, experimental playlist ID formed by replacing
the initial UC of the supplied channel ID with UUSH. We request confirmation
of that specific construction and will not assume it guarantees Shorts status.
Requested projection: nextPageToken,items(snippet(videoOwnerChannelId),contentDetails(videoId,videoPublishedAt)). We inspect page truncation without retaining
the token. We discard response bodies. We keep the approved channel identifier,
video identifier, owner match, optional publication timestamp and observation UTC.
There is no search, enrichment, content playback, media retrieval or delivery.

The worker compares video identities across nine owners, across 24 rounds and within each page, flags
identity conflicts, separates historical inventory, unknown times and fresh
publications and counts repeats across the day. It computes age at first detection,
coverage with uncertainty and a source priority ordered by successful checks,
then distinct in-window publications. The operator sees one ranked table, private
JSON and CSVs. If accepted we will follow applicable independent-source labeling
and all approval conditions. No views, likes, comments, inferred revenue or
public recommendations are proposed. This application does not request
36-month statistics storage. All local observations, reports and copies are
proposed for deletion by T+48h, or earlier on revocation. No backup or downstream
media transfer is proposed. The controls remain in offline qualification.

Please confirm in writing for this project and audience:
1. Is this experimental playlist ID method supported and permitted for this use?
2. Does the analytics amendment cover the cross-owner identity checks, joint
   queue, cumulative counts and ranking despite III.E.2 and III.E.4.h?
3. Which calculated measures are authorized and which labels are required?
4. Are private local SQLite storage, CSV/JSON exports, operator-only visibility,
   48-hour disposal and use for a later human rights-review decision allowed?
5. What restrictions, additional consents, deletion obligations, deadlines,
   re-audit triggers or narrower scope apply? If any part is disallowed, please
   identify it explicitly.

## Fixed candidate roster from #64

1. @ThatLittlePuff — UClFN9LShD_Pv0wnSeUKbUZw
2. @OscarsFunnyWorld — UCwmGHKwW6AE_NBQ3CNcO9-A
3. @ChefCatChangAn666 — UCv5R_Lzpu-4PopdHiDaH7-A
4. @Kittisaurus — UCwcsDWGip6vtiZyCnvDoClQ
5. @OwlKitty — UCpLQXR116cLVUa1LRY8KS4w
6. @waltersanti — UC8P4HIRzjjnxU-MQX0QHLUw
7. @KittyCatsHub — UCF1Rpn0RGyQ3sceOurMBqPA
8. @wildcatlife0 — UCXUuoIv6vtfjGU3KvBK2qyw
9. @Hosico_cat — UCTCOnxnWsjYiFByBqTJbLOw

## Record the outcome privately, then update #51 with a redacted summary

- Review date, case reference, project alias, candidate digest and audience
- Disposition: pending / declined / narrower flow requires changes / permitted
- Covered fields, route, joins, age, ordering, data recipients and export
- Permission conditions and expiry. Privacy owner, deletion test and no-restore result
- Remaining gaps and reviewer decision
- Operational authorization: pending. Media and publishing authority: out of scope

Private receipts for the host administrator: provider_determination,
terms_review, retention_review and owner_launch. A hash binds bytes and cannot
authenticate an approval. Follow the pinned runbook only after technical review,
host time correction, revocation tests and separate launch approval. No private
receipt, credential, service identity or restricted reply belongs in GitHub.

## Official starting points

- https://developers.google.com/youtube/terms/developer-policies
- https://developers.google.com/youtube/terms/api-services-terms-of-service
- https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits
- https://support.google.com/youtube/contact/yt_api_form?hl=en
