# Status

Honest completion status. Categories: **Done and tested**, **Done but untested**, **Partial**, **Not done**.

Last updated: Slice 11 (offline approval and financial controls) built and tested, awaiting review. Slice 10 awaiting the owner's review. Slice 12 not started.

## Slice 0: Project foundation

| Item | Status | Notes |
|---|---|---|
| Git repository, `.gitignore` (no secrets, uploads, dumps) | Done and tested | Ignore rules checked; `.env` is excluded |
| Repository layout per CLAUDE.md | Done and tested | Seven empty app packages created |
| Django project with base/dev/prod settings | Done and tested | Prod guards tested in a subprocess |
| PostgreSQL connection and migrations | Done and tested | Migrates from an empty database; only `contenttypes` tables exist (see D-003) |
| `/api/v1/health/` | Done and tested | Unit tests plus real server, real database outage and recovery |
| `/api/v1/csrf/` | Done and tested | Sets the CSRF cookie |
| Default-deny permissions and error envelope | Done and tested | Unit tests |
| React app (TypeScript, routing, layout) | Done and tested | 17 unit tests, production build succeeds |
| Responsive navigation (drawer / sidebar) | Done and tested | Real Chrome at 360, 768 and 1280 px |
| CSRF-aware API client | Done and tested | Unit tests |
| Navigation for all 12 modules | Done and tested | Each shows "Not yet available" |
| Linting and formatting (ruff, oxlint, tsc) | Done and tested | `make check` passes |
| Test tooling (pytest, Vitest, Playwright) | Done and tested | |
| Makefile | Done and tested | `make check` run end to end |
| `.env.example`, README | Done but untested | README commands for the non-Docker route follow what was run, but were not replayed verbatim from a clean checkout |
| `docker-compose.yml` and Dockerfiles (Slice 0) | Done; confirmed by owner | The owner ran `docker compose up` and pasted logs: database ready, migrations applied, Django started, health check 200, Vite ready. I could not run Docker myself. The Slice 1 changes to Docker (below) are untested |
| Production build image (static React behind a TLS web server) | **Not done** | Out of scope for Slice 0; the frontend Dockerfile is development-only |
| Backend Dockerfile with production gunicorn | Partial | Gunicorn with prod settings was run outside Docker and works; the image itself is unbuilt |

## Slice 1: Custom user, authentication, sessions, application shell

| Item | Status | Notes |
|---|---|---|
| Custom `User` model before first auth migration | Done and tested | UUID key, lower-case CHECK constraints, status values, derived `is_active`. Migrates from empty and from the Slice 0 database |
| Argon2id password hashing, password policy | Done and tested | 12+ characters, common, numeric and similarity checks |
| Sign in / sign out / `me` | Done and tested | Server-side sessions, HttpOnly cookie, CSRF on every unsafe request including sign-in |
| Failed-attempt recording and lockout | Done and tested | Identical responses for unknown and known users; blocked attempts not counted; IP limit; administrator reset now has a screen (Slice 6) |
| Idle (30 min) and absolute (12 h) timeouts | Done and tested | Unit-tested with manipulated clocks; not waited out in real time |
| Active sessions list, end one session, **sign out other devices** | Done and tested | API tests (including cross-user attempts) and screen tests |
| Change password (ends other sessions) | Done and tested | Forced change for temporary passwords is enforced by the server and the screen |
| `create_initial_admin` command | Done and tested | No default credentials, refuses when users exist |
| Login page, protected routes, account page, session-ended notice | Done and tested | 35 unit tests; real Chrome at 360, 768, 1280 px |
| Real end-to-end check (real Django, PostgreSQL, cookies, CSRF) | Done | curl script, see TEST_REPORT |
| Docker changes (project name, conditional npm install) | **Done but untested** | No Docker daemon here. Please run the update steps in the README |
| Real iPhone, Android and Mac browsers | **Not tested** | Only Chrome on Linux was available. Layout was tested at phone, tablet and desktop widths, not on real devices |
| Login events in the audit log | Not done (Slice 3) | Attempts are recorded in `login_attempt` for now |
| Permissions on `/me` | Not done (Slice 2) | Every signed-in user currently sees all module links |
| Password reset, two-factor authentication | Not done (Slice 7) | An administrator-set password is the only recovery route until then |
| Users created in the application | Done (Slice 6) | The very first administrator is still created from the command line |

## Slice 2: Roles, permissions, scoped access

| Item | Status | Notes |
|---|---|---|
| Models: permission, role, role permission (with scope), user role (department, dates, revoke), record grant | Done and tested | Constraints in the database: unique rows, valid actions and scopes, date ranges, one live assignment per role and department |
| Seed: 120 permissions, 11 roles, default grants | Done and tested | Data migration plus `manage.py seed_rbac`; idempotent; never overwrites edits |
| Central engine `can()`, queryset filter, DRF permission class | Done and tested | Scopes ALL / DEPARTMENT / OWN / ASSIGNED, cumulative; record grants; union of roles; dates; revoked and inactive roles |
| Every view must declare its policy | Done and tested | A test scans all URLs and fails on a forgotten policy; default class denies a view with no module |
| APIs: catalogue, roles CRUD, matrix replace, assign and revoke roles, department list | Done and tested | Reading needs users.VIEW; changes need users.MANAGE_USERS |
| Protections: no self-escalation, Administrator lock-out guards, built-in roles undeletable | Done and tested | See D-037 |
| `/auth/me/` returns permissions and roles | Done and tested | |
| Navigation and routes filtered by permission | Done and tested | The server remains the authority; direct API calls are tested |
| Roles and permissions screen (matrix, scope selector, create/edit/delete/deactivate) | Done and tested | Read-only for people who may view but not manage users |
| Changing a role's permission changes API behaviour at once | Done and tested | Acceptance criterion; also checked live against a running server |
| Assigning roles to people from a screen | Done (Slice 6) | On the user page; sensitive roles through the Approval Centre |
| Creating departments | Done in Slice 4 | See the Slice 4 table |
| Default grants reflect how Tuleeni really works | **Needs your review** | They are my proposal (D-034) |
| Record grants from a screen | Not done | Engine and model are tested; no API or screen yet because no record types exist until Phase Two |
| Audit events for role and permission changes | Done in Slice 3 | See the Slice 3 table |
| Real devices (iPhone, Android, Mac, Edge) | Not tested | Chrome on Linux only |
| Docker with Slice 2 | Not tested | No Docker here. The migration runs on start; please try the update steps |

## Slice 3: Audit log

| Item | Status | Notes |
|---|---|---|
| Append-only audit table with tamper-evident hash chain | Done and tested | App layer, database trigger and restricted role (D-045, D-046, D-048). Tamper detection tested |
| Change and audit event commit together | Done and tested | If the event cannot be written, the change rolls back |
| Sign-ins, failures, blocks, sign-outs, ended sessions, password changes | Done and tested | One event per action |
| User creation, edit, activation, deactivation | Done and tested | Screens added in Slice 6 |
| Role create, edit, delete, permission changes, assign, revoke | Done and tested | Permission changes list what was added, removed or rescoped |
| Secrets never stored | Done and tested | Sanitiser at any depth; checked across a whole workflow and live |
| Request id, IP address, device on each event | Done and tested | Response carries `X-Request-ID` |
| Viewer API: list, filters, detail, event types | Done and tested | All 11 roles tested; only Administrator and Executive Director can view |
| CSV export | Done and tested | Needs `audit.EXPORT` (nobody has it yet), is itself audited, 50,000 row limit, formula-safe |
| Audit log screen | Done and tested | Filters, details with what changed, paging, cards on phones; checked at 360, 768, 1280 px |
| Earlier login history carried over | Done and tested | Marked `backfilled` |
| Restricted database role in Docker | **Done but untested in Docker** | Verified live against PostgreSQL 16 outside Docker (migrate as owner, serve as `tcos_app`, tamper attempts refused). Needs `TCOS_APP_DB_PASSWORD` in `.env` |
| Idle-session expiry audited | Not done | See D-051 |
| Failed sign-in stores the username as typed | Known limitation | See D-051 |
| Audit events for departments, approvals, documents, devices | Not started | Those features arrive in Slices 4 to 9; each will write events through the same service |
| Real devices (iPhone, Android, Mac, Edge) | Not tested | Chrome on Linux only |

## Slice 4: Organisation structure

| Item | Status | Notes |
|---|---|---|
| Departments (nesting, head, archive and restore) | Done and tested | Cycles refused; archive blocked with a plain reason (D-059, D-060) |
| Positions (reporting lines, head post, archive) | Done and tested | Reporting lines may cross departments |
| Staff assignments (assign, transfer, make main, end, reporting override) | Done and tested | History kept; no future-dated moves (D-057) |
| Department scope follows the main assignment | Done and tested | Moving a person changes what they can see in their current session (D-056) |
| Approval chains stored per department and request type | Done and tested | Used by the Approval Centre since Slice 5 |
| Starting structure (12 departments, head positions, Executive Director) | Done and tested | A proposal for your review (D-055); no people invented |
| Organisation screen (chart, departments, positions, staff, approval chains) | Done and tested | Checked at 360, 768 and 1280 px with very long names |
| Every change audited, with the department, in one transaction with the change | Done and tested | Failed audit write undoes the change |
| Restricted access: administration at ALL scope; archive Administrator only | Done and tested | All 11 roles tested, plus department-limited grants refused |
| Migrations reverse and re-apply; fresh database | Done and tested | Seed is repeatable and never undoes edits |
| Two people changing the structure at the same moment | Built, not tested | One database lock serialises changes; there is no concurrent-writer test |
| Seed and structure on the Docker stack | **Done but untested in Docker** | Same migrations ran against PostgreSQL 16 outside Docker |
| Hierarchy-based approver resolution | Done and tested | Slice 5 |
| Staff directory for offline use | Not started | Declared as readable offline; built in Slices 9 and 10 |
| Bulk import of staff or departments | Not started | Not requested |

## Slice 5: Approval Centre

| Item | Status | Notes |
|---|---|---|
| Requests: draft, submit, review, approve, reject, cancel, comment | Done and tested | Server-side state machine; every illegal transition refused (409) |
| Official numbers `TCOS-REQ-YYYY-NNNNNN` | Done and tested | Row-locked sequence; unique under parallel submission |
| Multi-step routes from the Slice 4 chains, with escalation | Done and tested | D-068; route frozen at submission |
| Nobody decides their own request | Done and tested | In the service, through the API, and by a database trigger |
| Append-only history | Done and tested | Application, trigger and restricted database role; verified live as `tcos_app` |
| In-app notifications | Done and tested | No e-mail: no mail server is configured |
| Sensitive role grants need a second person (principle 3) | Done and tested | D-065; direct grant refused; requester, grantee and non-Board approvers cannot approve top roles |
| Role edits cannot bypass it | Done and tested | D-067 |
| TZS limits explicit, versioned, changed only by approval (principle 2) | Done and tested | Screen shows the limits in force and whether ratified. **Numbers still provisional and unratified** |
| HIGH-risk decisions ask for the approver's password | Done and tested | |
| Access review screen and DATA_SOVEREIGNTY.md (principle 1) | Done and tested | Live from permission tables; viewing is audited |
| Hosting region | **Open owner decision** | Shown as "not decided" |
| Open requests block archiving a department | Done and tested | Uses the Slice 4 hook |
| Screens: My requests, Pending my approval, All, detail, new request, role grant, limits, access review | Done and tested | Vitest, and Playwright at 360, 768 and 1280 px |
| Routing by amount (who approves what) | Not started | Risk is recorded only; needs the owner's rules (SCHEMA 9.7) |
| Reassigning a request, attachments, links to other records | Not started | Not requested yet; attachments arrive with uploads in Slice 7 |
| Offline-created drafts | Fields ready, not exercised | Slices 9 to 11 |
| Concurrent decisions by two approvers | Tested | Test uses real parallel database sessions |
| Docker stack with Slice 5 | **Done but untested in Docker** | Same migrations ran on PostgreSQL 16 outside Docker |
| E-mail notices, request deadlines and reminders | Not started | |

## Slice 6: User management and dashboards

| Item | Status | Notes |
|---|---|---|
| Users list: search, filter by status, sort, pages | Done and tested | Server-side; shows department, position, roles, status, last sign-in |
| Create user, edit details | Done and tested | One-time temporary password, must change at first sign-in |
| Deactivate and reactivate, clear sign-in lockout | Done and tested | Ends sessions at once; last Administrator and yourself protected |
| Give and remove roles on the user page | Done and tested | Sensitive roles point to the Approval Centre (D-065) |
| Temporary password reset | Replaced in Slice 7 | Now "send a reset link" to the e-mail on record (D-076) |
| Department assignment | Done, in Organisation | Follows the main post (D-056); shown on the user page, changed in Organisation |
| Dashboard: figures, approvals, finance, notifications, activity | Done and tested | Permission-gated at the API; every figure labelled (D-074) |
| Reference figures 85 / 42 / 43 / 15 | Done and tested | Unverified, labelled; employees go live from staff assignments |
| Children, projects, finance totals | **Not possible yet** | Those modules do not exist; shown as reference or "No data yet" |
| Department dashboard | Done and tested | D-075 |
| Print stylesheet | Done and tested | Browser test checks print layout; no real printer or PDF checked |
| Responsive at 360, 768, 1280 px | Done and tested | Dashboard, users, user page, department dashboard |
| Verifying a reference figure | Not started | Owner to decide who may do it |
| Bulk import of users, user photos | Not started | Not requested |
| Reset by e-mail, 2FA, uploads | Done in Slice 7 | See below |

## Slice 7: Password reset, two-factor, document uploads

| Item | Status | Notes |
|---|---|---|
| Forgot and reset password pages, e-mail link | Done and tested | Single-use hashed 60-minute token in the URL fragment; same answer for unknown accounts; rate limited; ends all sessions; audited |
| Real e-mail delivery (SMTP) | **Done but untested** | Console and in-memory backends tested; SMTP settings documented, never run against a mail server |
| Administrator "send reset link" | Done and tested | Goes only to the e-mail on record; admin never sees a password (D-076) |
| Two-factor (TOTP) enrol with QR, confirm, sign-in step | Done and tested | Secrets encrypted; replay protection; shares the lockout (D-078, D-079) |
| Recovery codes | Done and tested | Hashed, one use each, renewable |
| Disable two-factor | Done and tested | Needs password and code; not allowed when the role requires it |
| Require two-factor per role | Done and tested | Enforced by the API; Roles screen toggle |
| Lost phone | Done and tested | Administrator reset for ordinary accounts; console command for sensitive ones (D-080) |
| Real authenticator app / camera scan | Done but untested | Codes verified against the standard algorithm only |
| Private file storage, upload, download, archive | Done and tested | Random names, content checks, SHA-256, authenticated permission-checked download, audited (D-081) |
| Attachments on approval requests | Done and tested | Requester adds while open, removes only in draft (D-082) |
| Virus scanning | **Partial** | Hook and clearly marked stub; files show "not virus-scanned". ClamAV client untested (D-083) |
| Files encrypted at rest | Not done | Use host disk encryption; see DATA_SOVEREIGNTY.md |
| Offline attachment | Not started | Uploads are online-only (D-084) |
| Docker volume for files | Done but untested | No Docker daemon available |
| Responsive at 360, 768, 1280 px | Done and tested | New pages and attachment list |

## Slice 8: Device registry, enrolment and revocation

| Item | Status | Notes |
|---|---|---|
| Register a device, one-time enrolment code (hashed, shown once, expires) | Done and tested | D-090 |
| Enrolment with a non-extractable device key and signature (proof of possession) | Done and tested | Server side tested with generated keys **and** a real Chrome signature (D-089) |
| Link a session to a proven device; `/auth/me/` reports offline permission | Done and tested | D-092 |
| Revoke (ends sessions at once, wipe instruction, audited), suspend, reactivate with identity check, lease, extend lease | Done and tested | D-090 |
| Deactivating a user revokes their devices; resets end device sessions | Done and tested | |
| Held changes from blocked devices; independent reviewer | Done and tested | Applying accepted changes is not built (D-104) |
| Administrator screens (devices, held changes), "my devices" panel | Done and tested | Mocked-API browser tests at 360, 768, 1280 px; a table overflow at 360 px was found and fixed |
| Logout tells the client to clear or keep local data | Done and tested (server) | The client store it refers to does not exist until Slice 10 |
| Lock screen after 5 minutes of inactivity | Done and tested (Slice 10) | Browser-enforced; see D-105 |
| Wipe of local data on the device | **Partial** | The client deletes its key on a wipe instruction; there is no local data store yet |
| Real phones, an iPhone, a Windows/Mac install | **Not tested** | iPhone tester not yet named (D-088) |
| Docker stack end to end | **Not tested** | No Docker daemon available |
| Device permission grants | Provisional | Part of the unratified D-034 matrix (D-091) |

## Known limitations

- Roles and permissions exist, but no real record types exist yet beyond users, organisation, approvals and the audit log, so permissions decide mainly navigation, user and role management, approvals and audit.
- Sessions: an idle session expires on the server after 30 minutes but the page only notices on its next request.
- The institutional figures (85 / 42 / 43 / 15) appear on the dashboard only as labelled, unverified reference figures (D-074).
- Slice 7: an administrator sees the one-time temporary password when creating an account, and can change the e-mail of ordinary accounts (D-077). The reset-confirm endpoint is not separately rate limited. Files are not encrypted by the application.
- Unknown API URLs return Django's default HTML 404 rather than the JSON error envelope.
- The test database was a throwaway local PostgreSQL 16 cluster, not the Docker `postgres:16` image.

## Phase One slices

| Slice | Status |
|---|---|
| 0 Project setup | Done and reviewed (Docker run confirmed by owner) |
| 1 Custom user, authentication, shell | Done and reviewed |
| 2 Roles, permissions, scoped access | Done and reviewed |
| 3 Audit log | Done and reviewed |
| 4 Organisation structure | **Done, awaiting review** |
| 5 Approval Centre | Done, awaiting your review |
| 6 Dashboard, user management, responsive polish | Done, awaiting your review |
| 7 Password reset, 2FA, document uploads | Done, awaiting your review |
| 8 Device registry, enrolment, revocation | **Done, awaiting your review** |
| 9 Synchronisation server | Not started (design written) |
| 10 Offline client (encrypted local store, sync engine, lock) | Not started (design written) |
| 11 Offline approval and financial controls | Not started (design written) |
| 12 Full verification and handover (includes all hybrid tests) | Not started |

## Planning documents

| Document | Status |
|---|---|
| `docs/SCHEMA.md` (now including devices and sync tables) | Draft, awaiting owner review of section 9 |
| `docs/HYBRID_ARCHITECTURE.md` | Design; decisions D-H1 to D-H8 resolved (D-H4 provisional). **Nothing in it is implemented yet** except the sync-ready conventions and session list |
| `docs/PROMPTS.md` | Updated for Slices 0 to 12 |

## Governance changes before Slice 9 (D-095 to D-100)

| Item | Status | Notes |
|---|---|---|
| People search tiers (full / Board directory / scoped) | Done and tested | API tests per role; usernames stripped for limited viewers; directory screen |
| Two-person verification of reference figures | Done and tested | API, screen and responsive tests. Figures are still **unverified**: needs real people |
| Designated Board representative with dates and audit | Done and tested | Request/approve/end through the Approval Centre; screen |
| Board representative approves the ED's 2FA reset; ED cannot approve own | Done and tested | Route, self-approval and ED-exclusion tests |
| 2FA reset through approval for required accounts | Done and tested | Direct reset refused; request form on the user page |
| Permission-based mandatory 2FA | Done and tested | Covers sensitive grants, new roles, department heads, Board representative. Disabled only in test settings; guard test |
| Real authenticator app, live HTTP check as `tcos_app`, Docker | **Not verified** | Tested with generated codes and the test database |
| Existing admins/ED must now set up 2FA | Operational | See ADMIN_SETUP section 10 |
| iPhone tester appointment | **Outstanding** | ED to name the person |
| Slice 9 synchronisation server | Built: see below | Governance first, then this |
| Production blockers (ClamAV, encryption at rest, backup/restore) | **Not done** | Mandatory before real data, Slice 12 |
| Owner safeguards in D-087 (dual authorisation, emergency access, child-safeguarding access, continuity, Board reports) | **Not done** | Recorded only |

## Slice 11: Offline approval and financial controls

| Item | Status | Notes |
|---|---|---|
| Risk level set by the server; any amount is HIGH until limits are ratified | Done and tested | D-106; screens say the limits are provisional |
| Real TZS thresholds | **Not done: needs the owner** | Provisional 200,000 / 2,000,000 are a proposal only |
| Decisions (review, approve, reject, cancel) refused from sync, always REQUIRES_ONLINE | Done and tested | 12 forged forms tested |
| Fresh online re-authentication for HIGH decisions (password, authenticator code, or `/auth/reauth/` within 5 minutes) | Done and tested (password path) | Authenticator-code path built, **not tested** end to end |
| Offline submissions enter the normal workflow; approver chosen by the server at arrival; never auto-approved | Done and tested | Hierarchy change while queued changes the approver (tested) |
| Approvers told an offline request arrived; history says it came from a device | Done and tested | |
| Pending-only policy for financial records (reusable) | Done and tested with a test-only model | Nothing financial exists yet to use it (Phase Two) |
| Quarantine review: list, inspect fields, accept (applies through push checks) or discard with reason; audited | Done and tested | D-110; screen tested at component level only |
| Applying an accepted change as the original person | **Owner to confirm** | D-110 |
| Real two-device or real-network test of any of this | **Not tested** | Backend tests drive the real API; no browser against the real server |
| Production blockers (malware scanning, encryption at rest, backup/restore) | **Not done** | Slice 12 |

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

