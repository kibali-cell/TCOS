# Status

Honest completion status. Categories: **Done and tested**, **Done but untested**, **Partial**, **Not done**.

Last updated: **Slice 12 (full verification and handover)**. Phase One is built and verified as far as this environment allows; it is **not** ready for real sensitive data until the conditions at the end of this section are met. Phase Two has not been started. Test evidence: `docs/TEST_REPORT.md`.

## Phase One summary (Slice 12)

### Done and tested (automated tests; commands and counts in TEST_REPORT.md)

* Accounts: creation, login/logout, lockout, no account enumeration, password reset, optional two-factor with recovery codes, sessions.
* Roles and permissions: configurable roles, several roles per user, scopes, record grants, central permission class on every API view (a test fails if a view lacks one).
* Organisation: departments, posts, assignments, reporting hierarchy, department restrictions.
* Approval Centre: workflows, self-approval prevention, concurrency, sensitive-role rules, TZS risk levels, re-authentication for high-risk decisions.
* Audit log: append-only (application and database trigger, restricted database role), hash chain verification, redaction of secrets.
* Dashboards and user management; responsive layout at 360/768/1280 px; print layout.
* Uploads: private storage, permission-checked download, content checks, virus scan (real clamd with test signatures), **encryption at rest of files (AES-256-GCM)**.
* Devices: registration, one-time enrolment codes, signed check-in, lease, suspension, revocation, wipe.
* Synchronisation server: change log, pull/push, idempotency, conflicts, quarantine/held changes, concurrency (50 parallel devices), restore handling.
* Offline client: encrypted local store, outbox, sync engine, inactivity lock, wipe rules, installable shell, storage-full and upgrade handling.
* Offline controls: approvals refused offline, offline requests arrive pending and are routed by the server, separation of duties.
* Backup and restore scripts, tested end to end into a fresh database with devices resynchronising.
* Database persistence across a database restart; migrations from an empty database.

### Done but untested (or tested only in part)

* Outgoing e-mail through a real SMTP server (console backend tested only).
* Authenticator-code path of high-risk re-authentication, end to end.
* Browser against the real Django server (browser suites use a fake API shaped like the real one).
* ClamAV with a full signature set (test signatures only).
* Application log files: not searched for sensitive data.

### Partial

* **Production deployment:** the Django image and gunicorn run outside Docker; the frontend image is development-only. **There is no production web-server image serving the built React app behind TLS.** This must be finished before go-live.
* Disk/database encryption at rest: depends on the hosting; the application encrypts files and two-factor secrets only.
* Off-site backup: scripts and restore are tested; no off-site destination or scheduled job exists yet.
* Idle sessions: the page notices expiry only on its next request.
* Unknown API URLs return Django's HTML 404, not the JSON error envelope.

### Not done

* Any real iPhone/iPad Safari, Android or other-browser testing (needs people and devices; **no tester has been named**).
* Docker Compose run of the final slices; Docker image builds.
* Third-party penetration test; load testing beyond 50 parallel devices.
* Real TZS approval limits (until ratified, any amount is high risk).
* All Phase Two modules (child welfare, education, medical, finance, HR, projects, procurement, stores, donors, reporting): only "Not yet available" placeholders exist.
* Native mobile app (not in scope for Phase One).

### Institutional ownership check

No personal names, personal e-mails or personal accounts appear in code, configuration, documents or git history (searched; commits use the neutral "TCOS Development" identity). **Recommendation:** register the domain and hosting account in the institution's name using an institutional mailbox held by two named custodians; host in a region the owner chooses (`TCOS_HOSTING_REGION`, see `docs/DATA_SOVEREIGNTY.md`); keep all secrets with the institution (ADMIN_SETUP section 20).

### Before real sensitive data may be stored

1. Owner review of Phase One. 2. Disk encryption on the server. 3. Off-site encrypted backup running and a restore rehearsed on the real server. 4. Scanner running with updating signatures. 5. Production web image with TLS finished and run. 6. A named person tests on a real iPhone/iPad. 7. Real TZS limits ratified. 8. At least two administrators and the sealed secrets in place.

## Owner decisions: implementation status (Slice 12b)

| Decision | Status |
|---|---|
| D-116 held-change audit (author / approver / applier) | **Done and tested.** An accepted held change is applied as the original user's change (the record's requester is the author). The audit event names the approver as actor and records `original_author`, `approved_by` and `applied_by` ("system: held-change apply") as separate facts, with device, change id, outcome and time. Refused applies and discards also name the original author and the reviewer. **Not done:** a *second* approver for high-risk held changes (the owner said "may"); today the normal checks at apply time and the approval hierarchy still apply to whatever is applied, and decisions can never be applied. |
| D-117 TZS thresholds | **Matches.** Any amount is high risk until the Board ratifies figures. **Not done:** the proposed band schedule, which Finance must prepare from real figures (low/medium/high bands, examples, approval authority) for formal Board ratification. |
| D-118 password hashing | **Matches for the server** (Argon2id first, old hashes upgraded at next login, no forced reset). The offline vault derives its key in the browser with PBKDF2 (D-105), documented as a separate trade-off. |
| D-119 audit by service functions | **Largely matches** (explicit service calls; signals only feed the sync change log). **Not done:** a test proving every item on the owner's list (including bulk paths and sensitive-record reads) writes an audit event in the same transaction. |
| D-120 independent auditor; ED 2FA reset by Board representative | **Done and tested.** New seeded role *Independent Auditor* (reads the audit log; reviews held changes; can give the independent verification of reference figures; nothing else). The reviewer of a figure may be a Board Member or an Auditor, never the person who changed the number and never the Executive Director. The Executive Director's own 2FA reset is approved by the designated Board representative (already built, D-098, tested in Slice 7), not by the auditor. The auditor is appointed by the Board; **no appointment has been made**. |
| D-121 HR Officer | **Done and tested.** HR keeps the `hr` module and has no `users` permissions, no roles, devices, audit or security settings. A migration removes the old user-list grant from an installed HR role (reversible). **Not done:** the employee directory itself (Phase Two); the existing limited name/post/department directory stays as it was. |
| D-122 donor 2FA by permission | **Already built (D-096) and now tested for donors.** A donor with only own-record donor access is not required to use 2FA; any account whose roles reach finance, users, audit, export, administration or other sensitive permissions is, whatever the role is called. There is no donor role in the system yet (Phase Two). |
| D-123 iPhone tester | **Pending.** The Executive Director must name one internal staff member with an iPhone or iPad; the auditor reviews the evidence but is not the tester. The Slice 10 iPhone acceptance test stays open. |
| Backups and key custody (ADMIN_SETUP 15, 20) | **Documented, not set up.** Positions fixed by the owner; actual names, the off-site provider (due diligence, Tanzania first), the separate backup account, MFA/access logging and the immutable recovery copy are **open actions** for the institution. |

## Slice 10: Offline client

| Item | Status | Notes |
|---|---|---|
| Installable app (manifest, icons, shell-only service worker) | Done and tested in Chrome | Service worker never touches `/api/`; only registers in production builds. Not tested on iPhone Safari or Android |
| Encrypted local store (AES-GCM, key from password, key only in memory) | Done and tested | D-105 |
| Lock screen, inactivity lock, wrong-password delay and wipe, offline-period limit | Done and tested | Browser-enforced only |
| Queue of changes, idempotent resend, retry with back-off, one sync at a time across tabs | Done and tested | Cross-tab lock tested only by code path (Chrome has Web Locks; no two-tab test) |
| Offline requests: create, edit draft, submit | Done and tested | General requests only, as the server allows |
| Approve, reject, review offline | Refused by design | No such control is offered offline |
| Status indicator, sync history, "Waiting to sync" badges | Done and tested | |
| Issues screen: conflict (keep server / use mine / edit), refused, needs-online, held | Done, **partly tested** | Server-side resolution tested in Slice 9; the screen is covered by unit-level checks of the engine, not a browser conflict test |
| Secure sign-out (keep locked / clear), clear local data with unsynced warning | Done and tested (component level) | |
| Device revoked: local data erased and server told | Done and tested | |
| Storage-full message | Done, **untested** in a browser | Handled in code and shown on the account page |
| Upgrade of an older local database | Scaffolded (version 1 only) | Nothing to migrate yet |
| Two devices in conflict in a browser | **Not tested** | Backend conflict logic is tested (Slice 9) |
| Real iPhone / Safari, Android, real network loss | **Not tested** | iPhone tester still to be appointed |
| Tests against the real Django server | **Not done** | Browser tests use a stateful fake of the API |
| Production blockers (malware scanning, encryption at rest, backup/restore) | **Not done** | Slice 12 |

## Slice 9: Synchronisation server (backend only; the offline client is Slice 10)

| Item | Status | Notes |
|---|---|---|
| Sync policy registry; test fails if a model has no policy or disagrees with the registry | Done and tested | Every model now declares a policy; none is CHILD_SENSITIVE |
| Change log with advisory lock, no content, append-only in the database | Done and tested | Migration 0002 triggers; `tcos_app` has no UPDATE/DELETE (setup_database_roles) |
| Pull: cursor, snapshot, scope, purge, tombstones, paging, protocol version, lost-response resend | Done and tested | |
| Push: ordered, per-mutation transaction, idempotent, permission re-checked, server-set values | Done and tested | |
| Conflicts and the three resolutions; non-overlapping merge | Done and tested | Merge proven with a test-only policy: no real record type merges yet |
| Quarantine of blocked or expired devices | Done and tested | |
| Sync history (own and administrators') and every outcome audited | Done and tested | Audit holds field names, never values |
| Rate and size limits | Done and tested | |
| 50 parallel devices with a concurrent puller | Done and tested | Test database, real parallel connections |
| Applying accepted quarantined changes | Done and tested (Slice 11) | D-110; owner to confirm the approach |
| Any screen for sync (history, conflicts) | **Not started** | Belongs with the offline client, Slice 10 |
| Real devices, real network loss, Docker | **Not verified** | |
| iPhone tester | **Outstanding** | ED to name the person |
| Production blockers (ClamAV, encryption at rest, backup/restore) | **Not done** | Slice 12, mandatory before real data |


## Phase Two, Slice 13: Child profiles and social welfare (2026-12-20)

**Done and tested (automated):** child records with tiered access; guardians, placements, case notes (append-only, corrections), care plans and reviews; safeguarding concerns and per-child restricted access; admission and exit through the Approval Centre; view auditing; live counts on the dashboard; Safeguarding Lead role (13 roles, 18 modules, 144 permissions); screens Children, Child record, Social Welfare overview. Backend 951 passed/1 skipped; frontend 164 unit tests; Playwright 78 and offline 10 passed.

**Done but untested:** real-phone use; visual review of the new screens at 360/768/1280 (new screens covered by unit tests, not by new Playwright specs).

**Not done / open:** no offline for child data (by decision); the Safeguarding Lead appointee is not named; real children's data must wait for the data-protection review, HTTPS and off-site backups; User Guide does not yet cover Slice 13 screens; Slices 14 onward not started.

## Phase Two, Slice 14: Medical (2026-12-20)

**Done and tested (automated):** medical records behind their own key (`medical`); health summary, visits, immunisations, growth, medicine courses with stop, medical documents; append-only at database level; view auditing without clinical text; "needs attention in 30 days" list; screens Medical (find a child, due list) and Medical record. Backend 970 passed/1 skipped; frontend 167 unit tests; Playwright 78 and offline 10 passed; migrations forward/back/forward on an empty database.

**Done but untested:** visual check of the new screens at 360/768/1280 and on a real phone; no new Playwright specs for medical; the document upload for medical files uses the Phase One component and is covered by policy tests, not by an upload test.

**Not done / open:** HIV or similar status field (deliberately not built, D-133); medicine stock/dispensing; growth charts; no offline for medical data (by decision); real children's data still waits for the data-protection review, HTTPS and off-site backups; User Guide not yet updated for Slices 13 and 14; Safeguarding Lead is "the manager" (D-130) but the role is not yet assigned to anyone.

## Phase Two, Slice 15: Education (2026-12-20)

**Done and tested (automated):** schools list; education summary; enrolment (one active school, end as completed/transferred/withdrawn); term results and attendance (append-only at database level, corrections); view auditing without scores; "needs attention" list; education documents policy; screens Education (find a child, attention list, schools) and Education record. Backend 989 passed/1 skipped; frontend 170 unit tests; Playwright 78 and offline 10 passed; migrations forward/back/forward on an empty database.

**Done but untested:** visual check of the new screens at 360/768/1280 and on a real phone; no new Playwright specs; the real document upload for education files (policy tested only).

**Not done / open:** fees and school requirements (Finance); grading scheme and class rankings (needs the Home's scheme); per-child medical grants for Department Heads (D-135); no offline for education data (by decision); real children's data still waits for the data-protection review, HTTPS and off-site backups; User Guide not yet updated for Slices 13 to 15; Safeguarding Lead (the manager) not yet assigned in the system.

## Education changes and Phase Two, Slice 16: Finance (2026-12-20)

**Education (owner decisions D-139, D-140), done and tested:** welfare staff read-only access to education; configurable grading scale (versioned, history preserved, grade worked out by the server and stored with the scale version), configurable assessment types, maximum score per result.

**Finance, done and tested (automated):** accounts (cash, bank, mobile money) with balances; categories; income recorded directly; expenses, transfers and reversals as Approval Centre requests that post only when approved; append-only ledger with database protection; no negative balances; ledger search and filters; monthly summary; CSV export (audited, formula-safe); receipts attached to entries; dashboard totals; screens Finance, Ledger, Entry. Backend 1023 passed/1 skipped; frontend 175 unit tests; Playwright 78 and offline 10 passed; migrations forward/back/forward on an empty database.

**Done but untested:** visual check at 360/768/1280 and on a real phone; no new Playwright specs for education or finance; real receipt upload (policy tested only); the approval screens' display of the payment details was checked by the serializer only, not by eye.

**Not done / open:** the Board has not been recorded as ratifying the TZS limits, so every payment is HIGH risk until it does (this is by design); budgets, bank reconciliation, payroll, donor funds, financial statements (D-146); offline financial entry; income approval (D-143, owner's choice); grade scale change approval (D-140); per-child medical grants for Department Heads (D-135); User Guide not yet updated for Slices 13 to 16; Safeguarding Lead (the manager) not yet assigned; real data still waits for the data-protection review, HTTPS and off-site backups.

## Owner approval decisions (2026-12-20), D-147 to D-150

Done and tested: Finance Approver role; income needs independent verification with evidence (recorder cannot verify; no evidence, no posting; rejected never posts); grading scales proposed then approved by the Executive Director (proposer cannot; rejected never active; history preserved); Payment approval route (delegation tiers, out-of-budget escalation, Board-only activation, proposing activates nothing); TZS limits still high risk until ratified.
Partial / open: no budget module, so "out of budget" is declared by the requester; Board has not ratified the limits or the route (provisional); Executive Director can currently ratify TZS limits (D-149); no one is assigned the Finance Approver role yet; browser-level specs for these screens are unit tests only (Vitest), not Playwright.

## Slice 17: Human Resources (2026-12-21)

Done and tested: employee directory (number, search, filters), add/change basic details, personal tier (restricted, audited views, no values in audit), end employment with reason, no deletion (DB trigger), HR documents (HR key), leave types, leave requests with server-counted working days, overlap and balance checks, approval by the employee's department head (Executive Director escalation), self-approval blocked, balances. Screens: HR, Employee. 21 backend tests + 4 Vitest.
Partial / not built: see D-155 (payroll, self-service leave, holidays, contracts, performance, training, attendance, carry-over, reports). Ending employment has no approval step (D-152). Personal tier not field-encrypted. No Playwright spec for HR screens. No staff are assigned to the HR roles on the live system yet.

## Governance decisions of 2026-12-21 (D-156 to D-160)

Done and tested: approving authority/date/limits recorded for TZS limits and the payment route; employer-initiated termination needs Executive Director approval (Board representative for the Executive Director; employee never decides own); statutory annual leave (28 calendar days per 12-month cycle, floor enforced, cycle boundary).
Not done / open: Home's staff leave policy not confirmed (provisional); role assignments, department heads and reporting lines await the Executive Director's written confirmation (nothing is assigned); Board/ED ratification of limits and route outstanding; no designated Board representative recorded in the system yet (needed before an Executive Director termination could be decided); no Playwright spec for HR.

## Slice 18: Procurement and Stores (2026-12-22)

Done and tested: items with codes and reorder levels, low-stock flag, append-only stock ledger, issue to department, returns, adjustments approved by the Executive Director, suppliers, purchase requisitions through the Approval Centre (department head), purchase orders (price tolerance, one per requisition), goods received notes (partial delivery, stock update, over-receipt refused), separation of duties (raiser, orderer, receiver), cancellation rules, audit, database protection, documents on orders/requisitions (API), screens Stores and Procurement. 25 backend tests + 4 Vitest.
Partial / not built: no link between an order and a payment in Finance; no competitive-quote rule (e.g. three quotes) or supplier approval; no budgets; one order per requisition and one line type per form (the form raises one-line requisitions; the API accepts several); no stock-take sessions, batch/expiry tracking, locations or barcode; no screen for attaching quotes/invoices to orders (the API supports it); no edit screen for items/suppliers (API only); no unit-of-measure conversion; no Playwright specs for these screens; no staff assigned to the Storekeeper/Procurement roles on the live system.

## Procurement decisions of 2026-12-22 (D-167 to D-171)

| Area | Status |
|---|---|
| Order tolerance: over 10% needs approval before placing; one order per requisition | Done and tested |
| Anti-splitting (aggregate by supplier and department, 30 days) | Done and tested |
| Quotations (tiers, documents, selection reason, emergency/sole-source exception by ED) | Done and tested. Thresholds provisional; constants, not editable on screen |
| Payment linked to purchase order; invoice, receipt confirmation, exception approval | Done and tested |
| Goods-received discrepancy report | Done and tested |
| Procurement Officer / Storekeeper cannot be one person | Done and tested |
| Named Procurement Officer and Storekeeper assigned | Not done: the Executive Director must confirm the names (D-171) |
| Screens (quotations, requests, PO picker, exception fields, discrepancy) | Done; component tests only, no browser test or real-device check |
| Not covered | No budgets module (out-of-budget is requester-declared); no part-order splitting; Home must confirm thresholds |

## Slice 19: Donors (2026-12-23)

| Area | Status |
|---|---|
| Donor records (individual/organisation), consent, anonymity flag, archive | Done and tested |
| Pledges (received/outstanding/overdue, cancel with reason) | Done and tested |
| Gifts linked to Finance income; confirmed only after independent verification | Done and tested |
| Communications log with consent rule | Done and tested |
| Summary (confirmed, restricted/unrestricted, pledges) | Done and tested |
| Screens (Donor Management, income form gift picker) | Done; component tests only, no browser test or real-device check |
| Donor Relations Officer role assigned | Not done: Executive Director must name the person (D-173) |
| Restricted gifts: recorded and reported, spending **not** enforced | Partial (D-174) |
| Receipts/acknowledgement letters generated by the system, donor statements, exports, reminders | Not started |
| Donor data field-level encryption | Not started (same as HR personal tier) |

## Slice 20: Projects (2026-12-29)

| Area | Status |
|---|---|
| Projects, milestones, append-only progress log | Done and tested |
| Start and closure approved by the Executive Director (Approval Centre) | Done and tested |
| Hold/resume, cancel before start, overdue milestones, summary | Done and tested |
| Expenses charged to a project; spend shown (reversals net off) | Done and tested. Reporting only |
| Dashboard "Active projects" live count | Done and tested |
| Screens (Project Management, project picker on payment form) | Done; component tests only, no browser test or real-device check |
| Budget enforcement, fund tagging, fund accounting | Not started (D-179) |
| Team members, tasks, risk log, project documents, department scoping | Not started |
| Project Manager role assigned | Not done: Executive Director must name the person |
