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

