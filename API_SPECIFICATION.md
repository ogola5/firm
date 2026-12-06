# API Specification

All application APIs use `/api/v1/`. Interactive OpenAPI documentation is available at `/docs`.

Accounts and sign-in (company email; see [ACCOUNTS.md](ACCOUNTS.md)):
- `POST /api/v1/auth/login` `{email, password}`. The email must end `@kpc.co.ke` (422 otherwise). Responses:
  - 401: the same message for an unknown address or a wrong password.
  - 429: locked after 5 wrong passwords, for 15 minutes.
  - 403 `{detail: {message, account_status}}`: the password is right, but the account is `UNVERIFIED`, `PENDING_APPROVAL`, `REJECTED` or `DISABLED`.
- `GET /api/v1/auth/me`
- `GET /api/v1/auth/demo-accounts` (seeded synthetic accounts only)
- `GET /api/v1/enrolment/options` (public): roles a person may request, sections, password length, whether the demo mailbox is on
- `POST /api/v1/enrolment/start` (public) `{email, display_name, staff_number, job_title?, requested_role, requested_section?}`. Returns 202 with the same message whether or not the address already has an account.
- `POST /api/v1/enrolment/verify` (public) `{email, code, password}`. The account becomes `PENDING_APPROVAL`, and the administrators are notified.
- `GET /api/v1/enrolment/requests` (System Administrator): waiting and rejected requests, with duplicate staff-number warnings
- `POST /api/v1/enrolment/requests/{id}/approve` `{role?, section?}`: the administrator's role and section win over the request
- `POST /api/v1/enrolment/requests/{id}/reject` `{reason}`: the reason is shown to the person
- `POST /api/v1/auth/password-reset/start` (public) `{email}`. Always returns 202.
- `POST /api/v1/auth/password-reset/complete` (public) `{email, code, password}`
- `GET /api/v1/account`: My account (details, approval, last sign-in, what you can do and see)
- `POST /api/v1/account/password` `{current_password, new_password}`. Returns a fresh token; all other sessions end.
- `GET /api/v1/demo/mailbox?email=` (demonstration only; 404 when `DEMO_MAILBOX=false`)
- `GET /api/v1/access/roles` (System Administrator)

People and access:
- `GET /api/v1/users` (HR Officer and System Administrator)
- `GET /api/v1/users/summary` (HR, Maintenance Manager, General Manager O&M and System Administrator; counts only)
- `GET /api/v1/hr/appraisal?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` (HR-only attributed contribution evidence and timing measures; no fault narratives)
- `POST /api/v1/users` (System Administrator; `{email, display_name, staff_number?, job_title?, role, section, password}`, with the same email and password rules as enrolment)
- `PATCH /api/v1/users/{id}/status` (System Administrator)
- `PATCH /api/v1/users/{id}/access` `{role, section}` (System Administrator; not their own account): change a person's level and section. The person's current session ends at once, and they are emailed. The change is audited as `USER_ACCESS_CHANGED`.

The user payload (`/auth/login`, `/auth/me`) includes `access`: `{level, level_label, home, home_title, home_purpose, scope, menu[{key,label}], can[], version}`. It is built on the server from the account's approved role and section (see ACCOUNTS.md).
- `GET /api/v1/users/audit` (System Administrator)
- `GET /api/v1/chief/team` (Chief Technician; active status, availability, workload and competencies for the Chief's ST/PT pool)
- `PATCH /api/v1/me/availability` (Senior/Principal Technician; set `availability_status` to `AVAILABLE` or `UNAVAILABLE`)
- `PATCH /api/v1/chief/team/{user_id}/competencies` (Chief Technician; update competencies for an ST/PT in the same section)
- `GET /api/v1/chief/workspace` (Chief Technician; section-only active faults, review queue, escalations and team workload)

Visibility is enforced by the API: section technical roles are filtered to their assigned section, HR cannot access raw fault/equipment records, and the Managing Director/CEO receives summary analytics only. HR contribution evidence contains no individual fault narratives. See [ROLE_ACCESS_MATRIX.md](ROLE_ACCESS_MATRIX.md).

Equipment:
- `GET /api/v1/equipment?search=...` (matches tags and plain descriptions: "11-MOV-501", "mov 501", "tank 601 inlet valve", "T601 inlet"; best match first; section-scoped for technical roles)
- `GET /api/v1/equipment/{id}`
- `GET /api/v1/equipment/{id}/history`

Assistant ("Ask", everyone signed in):
- `POST /api/v1/assistant/ask` (`question`, up to 500 characters) → `answer`, `sources` (`kind`, `label`, `link`), `used_ai`, `model`, `note`. Records are collected within the asker's permissions; a model (OpenRouter, `ASSISTANT_MODEL` then `ASSISTANT_FALLBACK_MODEL`) writes the answer from them only when `OPENROUTER_API_KEY` is set. Limited per person per hour.
- `POST /api/v1/assistant/{id}/feedback` (`helpful`); `GET /api/v1/admin/assistant` (recent questions, for the System Administrator).

Admin console (System Administrator; `developer` tools need the developer / owner account):
- `GET /api/v1/system/config` (public: banner and feature switches)
- `GET /api/v1/admin/health` (version, database and migration, background timer, files, mail, sync conflicts, recent errors, demo reset state)
- `GET /api/v1/admin/settings`, `PATCH /api/v1/admin/settings/{key}` (`value` or `reset: true`; only listed rules; banner and feature switches are developer-only; every change audited)
- `GET /api/v1/admin/organisation`; `GET|POST /api/v1/admin/equipment`, `PATCH /api/v1/admin/equipment/{id}`, `POST /api/v1/admin/equipment/import` (`csv`, `dry_run`; all rows checked first)
- `GET /api/v1/admin/audit?kind=access|signin|settings|equipment|developer&search=`
- Developer: `GET /api/v1/admin/people`, `POST /api/v1/admin/view-as/{user_id}` (a one-hour token with a `view_as` claim; the server refuses every non-GET request made with it), `POST /api/v1/admin/demo/reset` (`confirm: "RESET"`; runs in the background)

Faults:
- `POST /api/v1/faults` accepts `seen_via` (`SCADA` or `SITE_WALK`) and `observed_at` (when it was seen; not in the future, not older than 7 days), plus an optional equipment candidate, `equipment_confirmed`, the reporter's original equipment wording, known location, observed symptom, operating conditions and operational impact. Evidence is uploaded through the attachment endpoint. `send_to` (`Systems Automation`, `Electrical` or `Mechanical`) sends it straight to that section; empty means the section that looks after the confirmed equipment, or Systems Automation when the equipment is not identified. The `FAULT_ASSIGNED` event records `routing_strategy`: `DIRECT_TO_SECTION`, `REPORTER_CHOSE` or `SYSTEMS_AUTOMATION_FIRST`.
- `GET /api/v1/me/jobs` (investigating roles: `to_write_up`, `assigned`, `available` (open pickup: anything in the region nobody has taken, with `own_section`; safety first, then own section, then oldest), `helping` (jobs you were called in to), `returned` (write-ups the Chief Technician asked more on), `waiting` and `procedure_ready`)
- Open pickup: `action=acknowledge` lets anyone technical take an untaken job from any section; the first wins (`409 Already taken by …` after). Taking another section's job moves it to the taker's section (`TAKEN_FROM_OTHER_SECTION`, the original Chief Technician is told).
- `GET /api/v1/faults/{id}/helper-candidates`, `POST /api/v1/faults/{id}/helpers` (`user_id`, `note`), `DELETE /api/v1/faults/{id}/helpers/{user_id}`: the person on the job, a helper or the section's Chief Technician calls colleagues in from any section. Helpers see the job, can write up visits on it and are credited.
- `POST /api/v1/faults/{id}/assignments/{assignment_id}/write-up-note` (`note`): after the Chief Technician asked for more detail, the person on the job or a helper adds it; the check goes back to `PENDING`.
- `POST /api/v1/faults/{id}/visits` (write up a site visit afterwards: `on_site_at`, optional `back_in_service_at`, `found`, ordered `attempts` of `{action, result: worked|failed|partly}`, `parts`, `notes`, `workaround`, `request_signoff`). Times are the technician's, checked against the report time and the clock; timeline entries carry them and keep `recorded_at`. Writing up an allocated job that was not taken counts as taking it at arrival. With `request_signoff` (needs a step that worked and the back-in-service time) the fault is `RESTORED` at once with the recorded back-in-service time; the Chief Technician checks the write-up afterwards. Also accepted offline as sync event `VISIT_RECORDED`.
- `GET /api/v1/faults?queue=mine|section_open` (open work assigned to the signed-in user, or the user's section queue)
- `GET /api/v1/faults?history_scope=reported_by_me|worked_by_me&search=...` (previous-work search; no scope value returns the full permitted history)
- `GET /api/v1/faults/{id}`
- `GET /api/v1/faults/{id}/timeline`
- `GET /api/v1/faults/{id}/context` (equipment history, ordered section assignments, findings/recommendations, attachments, operator updates, diagnoses, interventions, approved procedures and review timeline)
- `POST /api/v1/faults/{id}/triage` (confirms the physical asset. Systems Automation and managers can route; whoever takes the job can confirm the equipment, keeping the current section)
- `POST /api/v1/faults/{id}/assignments/{assignment_id}/allocate` (optional: section Chief Technician gives the job to a particular available ST/PT, with priority, response target and instructions)
- `POST /api/v1/faults/{id}/assignments/escalate` (records required findings and recommendation; puts the current assignment into `AWAITING_CHIEF_REVIEW` without transferring ownership)
- `POST /api/v1/faults/{id}/assignments/{assignment_id}/review` (section Chief Technician approves/returns a hand-over, or checks a finished write-up: `APPROVE_COMPLETION` / `RETURN_COMPLETION` work on the finished assignment and never change the fault's status; hand-over approval creates the next linked section assignment)
- `POST /api/v1/faults/{id}/action?action=acknowledge|on_site|diagnose|restore`; `on_site`/`diagnose` on an untaken job take it; `restore` (needs a successful intervention) makes the fault `RESTORED` at once and queues the write-up check; `close` is rejected because Operations must separately confirm restoration
- `POST /api/v1/faults/{id}/operator-updates` (Operations adds progress information for responding sections)
- `POST /api/v1/faults/{id}/operator-confirmation` (`confirmed: true` closes a restored fault; `confirmed: false` requires comments and reopens work with the restoring section)
- `POST /api/v1/faults/{id}/attachments` and `GET /api/v1/faults/{id}/attachments/{attachment_id}` (authorized local evidence; PNG/JPEG/WebP/PDF/CSV/TXT/JSON/LOG, 10 MiB per file)
- `POST /api/v1/faults/{id}/diagnoses` (technical roles; supports multiple possible causes and attributes each diagnosis to the active section assignment)
- Diagnosis fields include `quick_check`, `fix_summary`, `workaround` and `risk_level`; high-risk fixes require supervisor approval
- `POST /api/v1/faults/{id}/interventions` (technical roles; outcomes: `SUCCESS`, `FAILED`, `IN_PROGRESS`; linked to the active section assignment)
- `POST /api/v1/faults/{id}/procedure-updates` (after a recorded successful intervention and technical completion)
- `POST /api/v1/procedure-updates/{id}/revisions` (contributing author; creates a new version)
- `POST /api/v1/faults/{id}/procedure-reuse` (records use of an approved procedure)
- `POST /api/v1/procedure-reuse/{id}/outcome` (contributing user confirms `SUCCESS` or `FAILED` after restoration)

Knowledge and intelligence:
- `GET/POST /api/v1/knowledge`
- `GET /api/v1/knowledge?source_type=LEGACY_PROCEDURE|FAULT_DERIVED`
- `POST /api/v1/knowledge/{id}/status`
- `GET /api/v1/procedure-updates/review-queue` (section Chief Technician/Chief Engineer or Supervisor)
- `POST /api/v1/procedure-updates/{id}/review` (technical approval/clarification, then supervisor publication)
- `GET /api/v1/procedure-updates/library` (approved latest versions only)
- `GET /api/v1/intelligence/equipment/{id}`
- `GET /api/v1/recognition/leaderboard` (SOCA-compatible local recognition model)
- `GET /api/v1/integrations/sap/status` (read-only integration is deferred; write-back is disabled)
- `GET /api/v1/analytics/overview`

### Knowledge capture, recognition, drawings and watch list ([KNOWLEDGE_CAPTURE.md](KNOWLEDGE_CAPTURE.md))

- **Pick-lists:**
  - `GET /api/v1/catalogue`: cause categories, action types and difference permanence.
  - `POST /faults/{id}/visits` also takes:
    - `cause_category`
    - `attempts[].action_type`
    - `drawing_difference {description, drawing_number?, permanence}`
- **Points:**
  - `GET /api/v1/points/me`: own balance, entries with reasons, redemptions, awards and rules.
  - `GET /api/v1/points/people?period_type=MONTH|QUARTER|YEAR&period=` (HR, MM, GM, SUP, ADMIN).
  - `GET /api/v1/points/people/{id}` (same roles).
  - `POST /api/v1/points/redemptions` (HR, never for themselves).
  - `GET` / `PUT /api/v1/points/rules` (PUT by HR; new values apply from then on).
- **Awards:**
  - `GET /api/v1/awards/shortlist?award_type=&period=&scope=`: the top five with evidence (HR, MM, GM, SUP, ADMIN). Quarters are financial-year quarters, for example `2026/27-Q2`.
  - `POST /api/v1/awards` (HR; one per type, period and scope).
  - `GET /api/v1/awards` (everyone).
- **Drawings:**
  - `GET /api/v1/equipment/{id}/drawings`
  - `POST /api/v1/equipment/{id}/drawing-differences` (technical roles)
  - `GET /api/v1/drawing-differences?status=REPORTED|VERIFIED|INCORPORATED|ALL`: chiefs see their own section; MM, GM, SUP and ADMIN see all.
  - `POST /api/v1/drawing-differences/{id}/review` `{decision: VERIFIED|REJECTED, note}`: CT or CE of the section, not the reporter.
  - `POST /api/v1/drawing-differences/{id}/incorporated` `{revision}`: ADMIN or MM, standing in for the drawing office.
  - `GET /api/v1/drawings?search=`, `POST /api/v1/drawings` and `PATCH /api/v1/drawings/{id}` `{document_url, revision}` (ADMIN). Linking a file marks the drawing DIGITISED.
- **Expert knowledge:**
  - `GET /api/v1/expertise/at-risk` (technical roles: own section; org-wide and HR: all)
  - `GET /api/v1/expertise/types`
  - `GET /api/v1/expertise/people`
  - `GET` / `POST /api/v1/expertise/sessions`
  - `POST /api/v1/expertise/sessions/{id}/review` (CT or CE of the section, not the expert or the writer)
  - `GET` / `POST /api/v1/expertise/questions`
  - `POST /api/v1/expertise/questions/{id}/answers`
  - `POST /api/v1/expertise/answers/{id}/accept` (the asker or the section chief; never your own answer)
  - `PATCH /api/v1/faults/{id}/assignments/{aid}/adviser` (Chief Technician of the section)
- **Watch list:** `GET /api/v1/analytics/watch-list?section=&limit=`: equipment with reasons, guidance and the back-tested accuracy. Technical roles see their own section; org-wide roles and GM see all.
- **Fault context** now includes:
  - `drawing_differences`, `drawings`, `expert_notes`, `equipment_type` and `watch`
  - `cause_category_label` on diagnoses and `action_type_label` on interventions
  - `adviser_name` on assignments

### Periodic reports ([REPORTS.md](REPORTS.md))

- `GET /api/v1/reports/periods?kind=week|month|year`: the current period and recent complete ones, plus the default (the last complete one)
- `GET /api/v1/reports/{kind}?period=&section=`: the report. Period keys:
  - week: Monday's date, `2026-11-16`
  - month: `2026-10`
  - financial year (July–June): `2025/26`

  Section leads always get their own section. The CEO gets `version: "headline"` (headline and trend only). OPS, SA, ST, PT, AE, E, SE and HR get 403.
- `POST /api/v1/reports/{kind}/email?period=&section=`: email the report to yourself
- `GET` / `PUT /api/v1/account/report-subscriptions` `{kind, enabled}`: which reports you receive by email (defaults by level)
- `POST /api/v1/reports/send-due` (System Administrator): send any due scheduled report that has not been sent yet. This normally runs automatically every 10 minutes, or via `python -m app.cli send-reports`.

### Analytics and intelligence

Every measure is defined in [METRICS.md](METRICS.md). Dates are local calendar days (Kenya time, `YYYY-MM-DD`); a period is at most three years. Every value is returned with `n`, the number of faults behind it.

| Endpoint | Who | Returns |
| --- | --- | --- |
| `GET /api/v1/analytics/measures` | analytics roles | Measure definitions, units, which direction is better, `min_n_to_compare` |
| `GET /api/v1/analytics/summary?start&end&section` | analytics roles | Headline measures for the period (default last 84 days), each with the previous period of the same length and a verdict: `better`, `worse`, `same`, `context` (volume), `too_few` (n < 5) or `no_data` |
| `GET /api/v1/analytics/trends?start&end&section&granularity=week\|month&measure=…` | analytics roles | `buckets` (`label`, `from`, `days`, `full_days`, `partial`) and `series[measure] = [{value, n}]`. Weeks start Monday. Partial buckets are cut short by the period edges. |
| `GET /api/v1/analytics/equipment-attention?start&end&section&limit` | org-wide, section leads | Equipment ranked by faults + repeats + 2 × came back after fix, with the reasons in words and the most common recorded cause |
| `GET /api/v1/analytics/sections?start&end` | org-wide, section leads (own section) | Per-section faults, first response, restore time, first-time fix, repeats, open now |
| `GET /api/v1/analytics/data-quality?start&end&section` | org-wide, section leads | Record completeness checks (unidentified equipment, no back-in-service time, late write-up, no cause, stale) |
| `GET /api/v1/intelligence/similar-faults?fault_id&limit` | technical roles, org-wide | Earlier faults most like this one: score 0–1, reasons, causes, what worked and what did not. Section roles only see their section's history (Systems Automation sees all). |

Analytics roles: org-wide (Maintenance Manager, GM O&M, Supervisor, System Administrator); section leads (Chief Technician, Chief Engineer), always limited to their own section whatever `section` is sent; and the Managing Director/CEO, who gets `summary` and `trends` only. Operations, HR and field technicians get 403. Similarity weights (`SIMILARITY_WEIGHTS`, default equipment 0.40, symptom 0.25, category 0.20, recency 0.15) and the reporting time zone (`REPORTING_TIMEZONE`) are configuration.

The HR appraisal endpoint returns attributed work evidence and time measures without equipment identifiers or individual fault narratives. Report volume is contextual only. The prototype recognition weighting is illustrative and not an approved appraisal policy.

The Chief Technician APIs are section-scoped. Allocation is optional (anyone free takes new work); when used it accepts only active, available ST/PT accounts from that section. The Chief Technician checks write-ups after the fix (a successful intervention is required before anyone can mark it working again) and approves hand-overs between sections. Operations confirmation remains a separate action and is required to close the fault. `GET /api/v1/chief/workspace` rows carry `write_up_to_check`, `handover_review`, `review_assignment_id` and `untaken_minutes`; closed faults are included while their write-up waits for a check.

GM O&M analytics include stage counts, section handoffs, wrong-first-assignment counts, timing baselines, repeat-fault context and knowledge reuse. The CEO response remains executive-summary-only. Synthetic data and timestamps are not operational performance claims.

Evidence files are stored locally under `backend/storage/attachments/` in this prototype and are excluded from Git. A deployment must provide persistent, access-controlled storage before relying on uploaded evidence. SAP integration remains deferred until the operational workflow is complete.

Synchronisation (see [OFFLINE_SYNC_DESIGN.md](OFFLINE_SYNC_DESIGN.md)):
- `POST /api/v1/sync/events`: apply queued offline events; per-event `APPLIED`, `DUPLICATE`, `CONFLICT` or `REJECTED`
- `GET /api/v1/sync/status`: counts by outcome, open conflicts visible to the caller, server time
- `GET /api/v1/sync/conflicts`: offline changes awaiting reconciliation
- `POST /api/v1/sync/conflicts/{event_id}/resolve`: `{"decision": "APPLY" | "DISCARD", "note": "..."}`
- `GET /api/v1/sync/history?limit=20`: upload batches with per-event outcomes

Operations:
- `GET /api/v1/health`: API and database reachability

Regions and escalation (see [ESCALATION.md](ESCALATION.md)):

| Endpoint | Who | What |
|---|---|---|
| `POST /api/v1/faults/{id}/escalate` `{"to": "SE" \| "CE", "reason": "..."}` | CT (to the SE) and SE (to the CE) of the owning or working section, in the fault's region | Raises the level (it never lowers it). Emails the SEs of the section in that region, or the section's CE. Records `FAULT_ESCALATED`. 403 if this person may not, 422 if the reason is too short. |
| `POST /api/v1/faults/{id}/escalation-guidance` `{"note": "..."}` | SE (level 1 or 2), CE (level 2) | Stores the guidance. Emails the CT and the assigned technician. Records `ESCALATION_GUIDANCE`. |
| `GET /api/v1/escalations` | SE (own section and region), CE (level 2 in own section), MM, GM, Supervisor, System Administrator | Open escalated faults, highest level first: reason, guidance, hours open, region and the actions this person may take. Other roles get 403. |

Fault list, detail, context and My jobs include:

- `escalation_level` (0 CT, 1 SE, 2 CE)
- `escalated_to`, `escalated_at`, `escalation_reason`, `escalation_guidance`
- `escalation_actions` (`to_se`, `to_ce`, `guide`) on detail and context

**Automatic escalation:**

- a safety report goes to the SE at once
- a fault on equipment fixed within `CE_REPEAT_DAYS` (30) goes to the CE at report time
- a fault not back in service after `SE_AFTER_HOURS` (8) goes to the SE on the next background check

**Regional scope:**

- Regional staff (ST, PT, CT, AE, E, SE) see equipment and faults only in their region, plus unidentified equipment.
- Out-of-region faults return 404, like out-of-section ones.
- Enrolment, approval, account creation and access changes take `requested_region` or `region` (Western, Nairobi, Coast). It is required for regional roles.
Knowledge library by equipment type: see [KNOWLEDGE_LIBRARY.md](KNOWLEDGE_LIBRARY.md#api) for the library, owner, withdrawal, write-up match and impact endpoints.

Notifications and procedure versions: see CHANGELOG.md (2026-11-30) for GET /api/v1/notifications, POST /api/v1/notifications/{id}/read, POST /api/v1/notifications/read-all and GET /api/v1/procedure-updates/{id}/versions. Revisions and improvements (builds_on_id) require change_reason (5+ characters).

## Parts and suppliers (procurement)

See PROCUREMENT.md for the endpoints under /api/v1/procurement: replacements step by step, the register of makers, suppliers and contractors, where each piece of equipment came from, and the scorecards.
