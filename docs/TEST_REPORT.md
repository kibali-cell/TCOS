# Test report

Results are recorded as run, including failures and things that could not be run.

## Slice 0

**Environment:** Linux, Python 3.13.18, Node 22.23.5, PostgreSQL 16 (throwaway local cluster, UTF-8), Google Chrome (system install). **No Docker daemon was available.**

### Summary

| Check | Command | Result |
|---|---|---|
| Backend lint | `ruff check .` | Passed |
| Backend format | `ruff format --check .` | Passed (32 files) |
| Frontend lint | `npm run lint` (oxlint) | Passed |
| Type check | `npm run typecheck` (tsc -b) | Passed |
| Pending migrations | `manage.py makemigrations --check --dry-run` | No changes detected |
| Migrate from empty database | new database, `manage.py migrate` | Passed (`contenttypes` 0001, 0002) |
| Backend tests | `pytest` | **12 passed** |
| Frontend unit tests | `npm test` (Vitest) | **17 passed** (3 files) |
| Responsive browser tests | `npx playwright test` | **6 passed** (2 tests x 3 viewports) |
| Production build | `npm run build` | Succeeded |
| Whole pipeline | `make check` | Passed |

### What the tests cover

**Backend (12):** health OK with a live database; health returns 503 with no host or error details in the response or the log when the database fails; JSON-only responses; CSRF cookie set; a view with no permission class is denied; error envelope for validation, not-found and permission errors; production refuses to start without a secret key or allowed hosts; production has DEBUG off, secure cookies, SSL redirect and HSTS; `check --deploy` reports no errors.

**Frontend unit (17):** API client (no CSRF header on GET, token on unsafe methods, token fetched when missing, failure when none can be obtained, error envelope mapping, non-JSON errors, network failures, 204 handling); system status states (loading, ok, 503, unreachable); navigation lists the dashboard and all twelve modules; dashboard contains none of the reference figures; unbuilt module shows "Not yet available"; unknown module shows not found; drawer opens and closes with the button, Escape and link choice.

**Browser (6):** at 360, 768 and 1280 px: permanent sidebar and no menu button on wide screens; hidden navigation, working drawer and Escape-to-close on narrow screens; no horizontal scrolling; navigating to a module shows the notice.

### Manual runtime verification (real processes)

| Scenario | Result |
|---|---|
| Django dev server + real PostgreSQL, `GET /api/v1/health/` | 200 `{"status":"ok","database":"ok"}` |
| Same request through the Vite dev proxy (as the browser does) | 200, same body |
| Frontend page served | Title `TCOS` |
| Database stopped while the server was running | 503 `{"status":"error","database":"unavailable"}` |
| Database restarted | 200 again without restarting the server |
| Server log during outage | One line per probe naming the error type only; no host, port, user or password |
| gunicorn with production settings | Health 200 over plain HTTP (exempt); other paths 301 to HTTPS; `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` present; unlisted `Host` header rejected with 400 |

### Problems found and fixed during testing

1. The e2e spec failed type-checking because the Node tsconfig had no DOM types. Fixed in `tsconfig.node.json`.
2. A formatting difference in `apps/core/api.py`. Fixed with `ruff format`.
3. The health view logged a full traceback on every failed probe, exposing the database host and port in server logs. Changed to log the error type only (D-009) and added a test.
4. Test servers started in one verification step were left running (killing a wrapper subshell does not stop the child). Noticed from an unexpected `Exit 1` notice, cleaned up, and the outage test was re-run cleanly. No stray processes remain.

### Not run, and why

| Item | Reason |
|---|---|
| `docker compose up --build` from a clean checkout | **Update:** the owner later ran it and pasted the logs (database ready, migrations applied, Django started, health check 200, Vite ready), so the Slice 0 criterion is met. Original note: no Docker daemon in the build environment. Only `docker compose config` (syntax and variable validation) was run; it passes, and it correctly refuses to resolve without `POSTGRES_PASSWORD`. **The Slice 0 acceptance criterion "docker compose up brings up all services" is therefore unverified.** |
| Playwright's own Chromium | Download blocked by the environment's network allowlist. Tests ran against the installed Google Chrome instead (D-010). |
| Docker image builds, container health checks | Same Docker limitation |
| Password reset, login, permissions, department restrictions, approvals, audit, persistence across restarts | Not built yet (Slices 1 to 8) |

### Suggested first check on your machine

`docker compose up --build` as described in the README, then open http://localhost:5173 and confirm the Dashboard shows "Server and database are reachable." Please tell me if anything fails; that result belongs in this report.


---

## Slice 1

**Environment:** same as Slice 0 (Linux, Python 3.13, Node 22, PostgreSQL 16 throwaway cluster, system Chrome). No Docker daemon.

### Summary

| Check | Command | Result |
|---|---|---|
| Backend lint and format | `ruff check .`, `ruff format --check .` | Passed (migrations excluded from lint: generated code) |
| Frontend lint, types | `npm run lint`, `npm run typecheck` | Passed, no warnings |
| Pending migrations | `makemigrations --check --dry-run` | No changes detected |
| Migrate from empty database | new database, `manage.py migrate` | Passed (`accounts.0001_initial` applied) |
| Migrate from the Slice 0 database | existing database with `contenttypes` only | Passed; reversible |
| Backend tests | `pytest` | **90 passed** (was 12) |
| Frontend unit tests | `npm test` | **35 passed**, 5 files (was 17) |
| Browser tests | `npx playwright test` | **12 passed** (4 tests x 3 widths) |
| Production build | `npm run build` | Succeeded |
| Whole pipeline | `make check` | Passed |

### What the backend tests cover (78 new)

- **Accounts (28):** creation, name and email normalisation, Argon2id hashes, weak and common passwords, similar-to-username passwords, case-insensitive uniqueness, invalid usernames and phone numbers, database refuses upper-case names and invalid status even if code is bypassed, `is_active` per status, `create_initial_admin` (environment input, password never printed, refuses when users exist, `--force`, password policy applies, no default credentials).
- **Sign in and out (34):** success; HttpOnly SameSite cookie; no secrets in responses; wrong password, unknown user and inactive account give **identical** responses; attempt recording with IP and agent; validation errors; CSRF required on sign-in and on authenticated requests; sign-out deletes the server session and a replayed old cookie is rejected; every protected endpoint rejects anonymous users; signing in again issues a new session key; deactivating an account ends access immediately; lockout after 5 failures blocks even the correct password; the lockout response is identical for unknown usernames; case-insensitive counting; lockout ends after the window; blocked attempts do not extend it; administrator reset; success resets the count; per-IP limit; `X-Forwarded-For` ignored by default and honoured only behind a configured proxy; absolute timeout; idle timeout; last-activity tracking; forced password change blocks ordinary endpoints but not account endpoints.
- **Sessions and password (12):** list shows my devices and marks the current one; no session keys or other users' sessions exposed; ending another session takes effect at once; cannot end my own session that way; cannot end another user's session (404); unknown session 404; **sign out other devices** ends only mine and only others; no-op is harmless; password change ends other sessions and keeps this one; needs the correct current password; policy enforced; new password must differ.
- **Settings and conventions (4 new):** Argon2 first, custom user model, cookie flags.

### What the frontend tests cover (18 new)

Route protection (anonymous redirected and sees no navigation; server unreachable shows retry, not sign-in; forced password change goes to the account page; session ending mid-use returns to sign-in with a notice); sign-in (sends trimmed username and CSRF header, shows server error and clears the password, lockout message, cannot submit empty form); sign-out calls the server; nothing stored in `localStorage` or `sessionStorage`; devices (list and "This device" marking, no sign-out on the current device, sign out one, sign out all others with count, disabled when none, load error); change password (mismatch never reaches the server, server reasons shown beside the field, success clears fields and reports other devices).

**Browser (12):** sign-in page fits 360, 768 and 1280 px with no sideways scrolling and a 44 px touch target; sign in, account page, device list, sign out, and no browser storage; plus the Slice 0 layout checks, now behind a signed-in mock.

### Live check with real processes (no mocks)

Django dev server, real PostgreSQL, real cookies and CSRF, driven with curl:

| Step | Result |
|---|---|
| Anonymous `/me` | 401 |
| Sign in without CSRF token | 403 |
| Sign in as a Windows laptop, then as an iPhone | both 200; session cookie is HttpOnly |
| Session list from the laptop | "Chrome on Windows" (current) and "Safari on iPhone" |
| Sign out other devices from the laptop | `{"ended":1}` |
| iPhone `/me` afterwards | **401** (signed out immediately) |
| Laptop `/me` afterwards | 200 |
| Sign out, then `/me` | 204, then 401 |
| 5 wrong passwords, then the correct password | 401 x5, then **429** |
| Server log | No password or traceback |

One step of my script (change password with a wrong current password) failed because of a quoting error in the script itself (invalid JSON sent), not the server. That case is covered by an automated test (`test_change_password_needs_the_current_password`).

### Problems found and fixed during testing

1. **Real bug:** signing in again while already signed in as the same user kept the same session key (Django's `login()` only rotates it when the user changes). This crashed with a duplicate key error and, more importantly, meant the key was not renewed on sign-in. Found by `test_signing_in_again_replaces_the_previous_session`; fixed (D-028).
2. Three of my own tests had wrong expectations (a field name containing "password", and an example password that is not similar enough to trip the similarity rule); corrected, not the code.
3. Lint: missing `__str__` on two models, one over-long line (the line in generated migration code is excluded from lint).
4. A blanket Prettier run changed the code style of existing files (semicolons, double quotes). I reverted the files I had not meant to touch and reformatted mine to the project style; recorded in D-033.

### Not run, and why

| Item | Reason |
|---|---|
| Docker run with Slice 1 (project name, conditional `npm install`) | No Docker daemon here. Please run the update steps in the README and tell me the result |
| Real iPhone Safari, Android Chrome, Mac Safari, Windows Edge | Only Chrome on Linux available. Layout checked at phone, tablet and desktop widths only |
| Idle and absolute timeouts in real elapsed time | Tested by moving timestamps, not by waiting 30 minutes or 12 hours |
| Production (gunicorn, HTTPS) sign-in, secure cookie in practice | Not repeated for Slice 1. Settings are asserted in tests only |
| Audit events for sign-ins, permissions, user creation in the app | Slices 2, 3, 6 |


---

## Slice 2: roles, permissions, scoped access

**Environment:** as Slice 1 (Linux, Python 3.13, Node 22, PostgreSQL 16 throwaway cluster, system Chrome). No Docker daemon.

### Summary

| Check | Command | Result |
|---|---|---|
| Whole pipeline | `make check` | Passed (exit 0) |
| Backend lint, format | `ruff check .`, `ruff format --check .` | Passed |
| Frontend lint, types | `npm run lint`, `npm run typecheck` | Passed |
| Pending migrations | `makemigrations --check --dry-run` | No changes detected |
| Migrate existing database (Slice 1 data) | `manage.py migrate` | Passed; existing superuser received the Administrator role |
| Seed is repeatable | `manage.py seed_rbac` run again | Created 0 of everything |
| Backend tests | `pytest` | **252 passed** (was 90) |
| Frontend unit tests | `npm test` | **54 passed**, 6 files (was 35) |
| Browser tests | `npx playwright test` | **21 passed** (was 12) |
| Production build | `npm run build` | Succeeded |

### Backend tests by area (162 new)

| File | Tests | Covers |
|---|---|---|
| `test_rbac_engine.py` | 45 | Every scope (ALL, DEPARTMENT, OWN, ASSIGNED) per action; no leakage between modules; users with no roles; anonymous and inactive accounts denied; record grants (one record, one action, one user, expiry, revocation); **union of several roles**; widest scope wins; narrow scopes combine; department-restricted role plus unrestricted role; same role in two departments; role valid dates (both boundary days); revoking or deactivating one role leaves the others; a changed role applies on the next check; `can()` and the list filter agree on every record across 16 scope combinations |
| `test_rbac_seed.py` | 23 | 120 permissions; 11 protected roles; the default matrix for each of the 11 roles; no blanket access; only the Administrator manages users; only the Medical Officer reads medical records; approval needs the assigned scope; seed idempotent and never overwrites edits; migration gives superusers the role; `is_superuser` grants nothing; first-admin command assigns the role |
| `test_rbac_roles_api.py` | 45 | **Each of the 11 roles**: `/auth/me/` reports exactly its permissions; role screens allowed or refused correctly; finance endpoints follow finance permissions; forbidden responses reveal nothing; **a user without access who calls the API directly is refused** (the interface hiding something is not security); anonymous gets 401; forced password change blocks module access; catalogue and role list |
| `test_rbac_management.py` | 27 | Create, rename, delete roles; duplicate names (case-insensitive); built-in roles undeletable; used roles undeletable; matrix replace validates every row and is atomic; **changing a role changes API behaviour immediately** (acceptance criterion); assignments with department and dates; two roles through the API; **nobody can give themselves a role, edit a role they hold, or remove their own roles**; users without Manage Users can change nothing; Administrator role must keep Manage Users; last working Administrator cannot be removed; an expired Administrator does not count |
| `test_rbac_scopes_api.py` | 15 | Through real HTTP: Department A user cannot see Department B records and vice versa; out-of-scope records are 404 not 403; in-department edit and delete; cannot move a record to another department by editing; create limited to own department; user with no department sees nothing; own and assigned scope; the client cannot choose who owns a record; expired role stops mid-session; removing one of two roles leaves the other; record grant opens one record, revocation closes it at once |
| `test_rbac_view_coverage.py` | 7 | Every URL is a DRF view; every view declares its permission policy; RBAC views name their module; the only unauthenticated views are health, CSRF and sign-in; the default permission class is the engine; the guard itself catches a forgotten policy |

### Frontend tests (19 new)

Navigation shows only modules the person may view; roles screen hidden without `users.VIEW`; a person with no roles sees only the dashboard; typing a forbidden module or the roles address shows a refusal and loads nothing; account page lists the person's roles; roles list with holder counts; matrix cells at the right scope; saves exactly the changed cells; removing access sends a smaller matrix; discard; server reason shown when a save is refused; warns before discarding unsaved changes; create role; built-in roles cannot be deleted from the screen and the Administrator cannot be deactivated; delete a custom role after confirmation; deactivation explains the effect; read-only for someone who may view but not manage; load error.

**Browser (9 new, 3 tests x 3 widths):** roles screen shows the whole matrix without sideways scrolling at 360, 768 and 1280 px; navigation shows only permitted modules; a forbidden module address shows a refusal.

### Live check with real processes (no mocks)

Django dev server, real PostgreSQL, real default roles and cookies:

| Step | Result |
|---|---|
| Welfare officer `/me` | Social welfare and child profiles: view, create, edit |
| Welfare officer and Medical officer list roles | **403** (no `users.VIEW`) |
| Administrator lists roles | 200, 11 roles with holder counts |
| Administrator removes "edit child profiles" from the Social Welfare role | 200 |
| Welfare officer `/me` again, **no new sign-in** | child profiles: view, create only (edit gone) |
| Administrator edits his own Administrator role | **403** `self_escalation` |
| Welfare officer tries to edit a role | **403** |
| Anonymous lists roles | 401 |
| Server log | No password, no traceback |

One step (administrator assigns a role to himself) returned 404 because my script failed to look up the user id, so it did not test the rule. That rule is covered by `test_nobody_can_give_themselves_a_role`.

### Problems found and fixed during the slice

1. The first seed attempt failed: I had given approver roles both "own" and "assigned" for the same permission, which the schema's one-scope-per-permission rule rejects. Fixed by making scopes cumulative (D-035) and keeping the widest scope per permission.
2. Lint: two models lacked `__str__`; one over-long line. Fixed.

### Not run, and why

| Item | Reason |
|---|---|
| Docker with Slice 2 | No Docker daemon here. The new migration and seed run on start; please try the update steps |
| Real iPhone, Android, Mac, Edge | Only Chrome on Linux |
| Assigning roles from a screen | Not built: needs the user list (Slice 6). API tested |
| Department creation from a screen | Slice 4. Department scope tested through a test-only model |
| Audit events for role and permission changes | Slice 3 |
| Whether the default grants fit Tuleeni | Needs the owner's review (D-034) |

## Slice 3: audit log

**Environment:** as Slice 2 (Linux, Python 3.13, Node 22, PostgreSQL 16 throwaway cluster, system Chrome). No Docker daemon.

### Summary

| Check | Command | Result |
|---|---|---|
| Whole pipeline | `make check` | Passed (exit 0) |
| Backend lint, format | `ruff check .`, `ruff format --check .` | Passed |
| Frontend lint, types | `npm run lint`, `npm run typecheck` | Passed |
| Pending migrations | `makemigrations --check --dry-run` | No changes detected |
| Migrate an empty database | `manage.py migrate` | Passed; empty chain verifies |
| Migrate the existing development database | `manage.py migrate` | Passed; 11 earlier login attempts carried over, chain intact |
| Backend tests | `pytest` | **380 passed** (was 252) |
| Frontend unit tests | `npm test` | **65 passed**, 7 files (was 54) |
| Browser tests | `npx playwright test` | **30 passed** (was 21) |
| Production build | `npm run build` | Succeeded |

### Backend tests by area (128 new)

| File | Tests | Covers |
|---|---|---|
| `test_audit_core.py` | 42 | Hash chain links and verifies; an edited, deleted or reordered row is detected (with the trigger disabled for the test); the model refuses save-over, delete and bulk methods; **the database refuses UPDATE, DELETE and TRUNCATE as owner and as the restricted role**; the restricted role cannot change `django_migrations`; **the change rolls back if the audit write fails** (create user, create role, set permissions, deactivate, sign in); sanitiser removes secrets at any depth; generic create, update, archive, delete hooks honour excluded fields; backfill of earlier login attempts |
| `test_audit_events.py` | 33 | Exactly one event per action; request id, address and device recorded; sign-in success, failure and block; sign-out and ended sessions; password change (one event, count of ended sessions); user create, edit, no-op writes nothing, deactivate and reactivate; self-deactivation and last-Administrator refused; role create, edit, delete; permission added, removed, rescoped; assign and revoke; **no password, token or hash in any event**; chain valid after a whole workflow; events outlive deleted actors |
| `test_audit_api.py` | 53 | **Each of the 11 roles**: only Administrator and Executive Director may view, nobody may export by default; anonymous 401; refusals reveal nothing; forced password change blocks viewing; no way to create, change or delete events through the API; newest first and paged; summary versus detail; every filter (text, actor, type list, outcome, object, request id, date range inclusive); **day boundaries follow Dar es Salaam time, not UTC**; bad dates and outcome give 400; own and department scope (other records are 404); export needs the export permission, is itself audited once, honours export scope, neutralises spreadsheet formulas, refuses over the limit without recording, ignores unknown filters |

### Frontend tests (11 new)

List with readable event names; refusal for people without audit access and no API request made; only filled-in filters are sent; details show old and new values; paging; empty and error states with the server's reason; export button only with permission, sends the security token, says the export was recorded; too-large export shows the server's reason; helper functions.

**Browser (9 new, 3 tests x 3 widths):** the log is readable at 360, 768 and 1280 px (table on desktop, one card per event on phones), details open, no sideways scrolling, buttons large enough to tap; navigation link and Export button follow permissions; no access shows no log.

### Live check with real processes (no mocks)

Migrations and `setup_database_roles` as the database owner, then the Django server started as the restricted role `tcos_app`:

| Step | Result |
|---|---|
| Health check | 200, database ok |
| Sign in as an Administrator | 200 |
| Create a role | 201 |
| Audit list filtered to role creation | 1 event, by that user |
| Export as Administrator (no export permission by default) | 403 |
| `UPDATE`, `DELETE`, `TRUNCATE` on the audit table as `tcos_app` | All refused: permission denied |
| `UPDATE` on `django_migrations` as `tcos_app` | Refused |
| Ordinary read as `tcos_app` | Works |
| `verify_audit_chain` | Intact, 14 events |
| Server log | No traceback, no password |

### Problems found and fixed during the slice

1. The first audit API test crashed: the permission engine looked up record grants (which hold a UUID) against the audit table's numeric key. The engine now skips record grants for models without a UUID key (D-053). This was a genuine bug that would have hit any numeric-key model.
2. A test expected 405 for writes on the log, but the permission check answers 403 first. Both refuse the request; the test now accepts either and checks nothing was written.
3. Lint and test housekeeping (long lines, a stale test database needing `--create-db`, a test-app migration for an excluded field).

### Not run, and why

| Item | Reason |
|---|---|
| Docker with the restricted database role | No Docker daemon here. The same steps were run by hand against PostgreSQL 16; please try the update steps and add `TCOS_APP_DB_PASSWORD` to `.env` first |
| Real iPhone, Android, Mac, Edge | Only Chrome on Linux |
| Audit of idle-session expiry | Not built (D-051) |
| Export of more than 50,000 events | Refused by design; narrow the filters |

## Slice 4: organisation structure

**Environment:** as Slice 3 (Linux, Python 3.13, Node 22, PostgreSQL 16 throwaway cluster, system Chrome). No Docker daemon.

### Summary

| Check | Command | Result |
|---|---|---|
| Whole pipeline | `make check` | Passed (exit 0) |
| Backend lint, format | `ruff check .`, `ruff format --check .` | Passed |
| Frontend lint, types | `npm run lint`, `npx tsc -b` | Passed |
| Pending migrations | `makemigrations --check --dry-run` | No changes detected |
| Migrate an empty database | `manage.py migrate` | Passed; 12 departments and 12 positions seeded |
| Reverse then re-apply organisation migrations | `migrate organisation 0001`, then `migrate` | Passed both ways |
| Backend tests | `pytest` | **535 passed** (was 380) |
| Frontend unit tests | `npm test` | **88 passed**, 9 files (was 65) |
| Browser tests | `npx playwright test` | **42 passed** (was 30) |
| Production build | `npm run build` | Succeeded |

### Backend tests by area (155 new)

| File | Tests | Covers |
|---|---|---|
| `test_org_models.py` | 25 | Starting structure (12 departments, one head position each, heads report to the Executive Director, no people, flat); re-seeding creates nothing and never undoes edits; every model declares a sync policy with no offline writes; **database refuses**: self-parent, archived-but-active, unstamped archive, duplicate titles, second head position, self-boss, second main assignment, duplicate current position, bad dates, self-reporting, a chain step naming the wrong target for its type, step 0 or a duplicate step |
| `test_org_services.py` | 63 | Create, edit, no-op writes nothing, version rises; **no cycles** for departments, positions and people (including mixed position and override loops) and checks use stored data not stale objects; head rules and clearing when the head leaves; first assignment becomes main and sets the person's department; transfer, make main, end; refusals (inactive, archived, future date, duplicate, second main); **archive blocked** by people, sub-departments, other departments' reporting lines and chains, and later-slice hooks, with counted reasons; archive cascade and restore rules; chains of every kind, replace, empty removes, validation, refused chain keeps the old one; exactly one audit event per change; **a failed audit write undoes the change**; audit chain intact after a workflow; tree shows names only |
| `test_org_api.py` | 66 | **Each of the 11 roles** read, create and archive (Administrator all; Executive Director all but archive; Board Member read only; the other eight nothing); anonymous 401; forced password change blocked; **department-limited grants refused**; CSRF enforced; no hard delete; validation envelope; list search, filters, archived views, paging; blockers shown before archiving; head, position, assignment, transfer, make main flows; reporting loop refused; people search returns names only; **moving a person changes what they can see in the same session**; a second assignment does not widen access; chain round trip and bad chains; options; tree; changes appear in the audit log with the department; a refused change leaves no event; **a department-scoped audit viewer sees only their department's organisation changes**; no email, phone or password in any response |

One Slice 3 test was changed on purpose: `update_user` no longer accepts a department (D-056), so that test now checks the department is refused. The Slice 2 guard test (every view has RBAC) now accepts subclasses of the RBAC permission class.

### Frontend tests (23 new)

Refusal without administration access with no API request made; chart shows nesting, heads, people, vacancies and reporting lines, asks for archived only when told, shows errors; departments list, blockers explained with the Archive button disabled, archive after confirmation, create with a server refusal shown in plain words, edit and name a head, view-only has no write controls; positions create, filter, blockers, cycle refusal shown; staff search, assign by finding a person by name, transfer, end (with cancel and a server refusal), view-only; approval chains load, edit, reorder, save, limit at the maximum, remove, switch request type, server refusal; paging helper including its page limit.

**Browser (12 new, 4 tests x 3 widths):** every section fits 360, 768 and 1280 px with very long department, position and person names and no sideways scrolling; tabs and buttons at least 40 px tall; the Organisation link and screen follow permissions; no access shows no screen.

### Live check with real processes (no mocks)

Migrations and role setup as the owner; Django server started as the restricted role `tcos_app`; real HTTP with CSRF and a session:

| Step | Result |
|---|---|
| Sign in as an Administrator | 200 |
| Tree | 12 seeded departments |
| Create department, position; assign a person | Created |
| Name the person head; set a two-step chain | 200, 200 |
| Archive while that person works there | 400 with "1 person still works in it (move them or end their assignments first)" |
| End assignment (head cleared), then archive | 200, 200 |
| Audit viewer, filtered to organisation | 8 events: created, updated, archived for departments, positions and assignments |
| Person's department after assignment ended | Empty |
| `verify_audit_chain` | Intact, 27 events |
| `DELETE` on the audit log as `tcos_app` | Permission denied |
| Server log | No traceback, no password |

### Problems found and fixed during the slice

1. Cycle and "archived parent" checks followed relations on objects the caller passed in, which can be out of date. They now read stored rows (found by a test that moved a department and then tried to close the loop).
2. The Slice 2 guard test only recognised the exact RBAC class, not the stricter organisation version that also demands institution-wide scope. The guard now accepts subclasses.
3. A person with a department-scoped role and no department gets a refusal (403), not an empty list. The engine was right; the test expectation was wrong.
4. A test assertion on the audit chain used attribute access on a dictionary; test helper tidy-ups; two Vitest queries matched more than one element.
5. A test sequence left the phone menu open over the page; it now closes it as a user would.
6. My first live-check label called a 400 on an archived department a "cycle refusal". It was the archived-department guard; cycles are covered by automated tests.

### Not run, and why

| Item | Reason |
|---|---|
| Docker stack with Slice 4 | No Docker daemon here. The same migrations and server ran outside Docker against PostgreSQL 16 |
| Two people editing the structure at once | One database lock serialises changes, but there is no concurrent-writer test |
| Real iPhone, Android, Mac, Edge | Only Chrome on Linux |
| Approval resolution from chains | Slice 5 |



## Slice 5: Approval Centre

**Environment:** as Slice 4 (Linux, Python 3.13, Node 22, PostgreSQL 16 throwaway cluster, system Chrome). No Docker daemon.

### Summary

| Check | Command | Result |
|---|---|---|
| Whole pipeline | `make check` | Passed (exit 0) |
| Backend tests | `pytest --create-db` | 595 passed (60 new for approvals and sensitive grants) |
| Frontend unit tests | `npx vitest run` | 98 passed (10 new) |
| Browser layout tests | `npx playwright test` | 45 passed (3 new: approvals screens at 360, 768, 1280 px) |
| Pending migrations | `makemigrations --check --dry-run` | No changes detected |
| Migrate an empty database, reverse `approvals` to 0001, apply again | `manage.py migrate` | Passed |

### What the tests cover

Every legal and illegal state change; self-approval through the API; the wrong approver; department limits; escalation when the requester is the only possible approver; two approvers deciding at once; request numbers unique under parallel submission; history refusing change; notifications; sensitive roles refused on the direct route, requester or grantee unable to approve, Administrator grants needing a Board Member, role edits unable to add sensitive access to a role with holders; TZS limits changeable only through an approved request; high-risk decisions needing the password.

### Live check against real PostgreSQL as the restricted role

Fresh database, migrated, `setup_database_roles` run, then connected as `tcos_app`:

| Attempt | Result |
|---|---|
| Insert a history row | Allowed |
| Update, delete, truncate the history | Refused: permission denied |
| Insert an APPROVE row whose actor is the requester | Refused by the trigger |
| Delete history as the database owner | Refused by the trigger |
| Limits in force | Version 1, 200,000 / 2,000,000, not ratified |

### Problems found during the slice

- A stale frontend test clicked Approve before typing the password; the page shows the password box up front. Test corrected, not the page.
- Lint: model methods out of the order the project style requires. Fixed.
- While continuing after a session break I overwrote `approvals/models.py` by mistake and rebuilt it from migration 0001; `makemigrations --check` and all 595 tests confirm it matches.

### Not run, and why

| Not run | Why |
|---|---|
| Docker stack | No Docker daemon available |
| Real devices and browsers other than Chrome on Linux | Not available |
| Multi-user load, and e-mail | No such feature / not configured |
| The approvals flow in a real browser against the real server | Browser tests use mocked API responses; the real server was exercised by backend API tests only |


## Slice 6: User management and dashboards

**Environment:** as Slice 5.

| Check | Command | Result |
|---|---|---|
| Whole pipeline | `make check` | Passed (exit 0) |
| Backend tests | `pytest --create-db` | 621 passed (26 new) |
| Frontend unit tests | `npx vitest run` | 105 passed (7 new) |
| Browser tests | `npx playwright test` | 51 passed (6 new: 4 screens at 360, 768, 1280 px, and print layout) |
| Pending migrations | `makemigrations --check --dry-run` | None |
| Empty-database migrate, reverse `core` to zero, apply again | `manage.py migrate` | Passed |

### What the tests cover

Users: viewing versus managing permissions, anonymous refusal, list columns, search, status filter, role filter, sort and paging; create with a one-time password (works once, forces change, never appears in the audit log or later reads); duplicates and bad input refused; edit changes only profile fields; deactivation ends sessions and is reversible; yourself and the last Administrator protected; lockout cleared; temporary password refused for yourself and for holders of Executive Director or Finance Officer roles; department-limited viewer sees only their department and gets 404 for others; no delete.
Dashboard: reference figures seeded unverified; labels for reference, verified and live; employees switch to live count and keep the old figure; no invented project numbers; finance absent for people without all-scope finance view (including a department-limited one); different roles see different figures; approvals counted from real requests; activity only for audit viewers and without change details or IP addresses; notifications are your own; department dashboard content and access (own department, all-access director, other department 404, unknown id 404).

### Live check against PostgreSQL as the restricted role

On a fresh database, with the server role `tcos_app`: an Executive Director record was created, a user was created through the service with a temporary password, the dashboard was built (85, 42, 43, 15 as reference figures, projects as none) and the audit chain still verified.

### Problems found during the slice

- The sidebar test counted navigation links; a Users link was added, so the expected count went from 15 to 16 (intended).
- A test used a 2-letter username that the username rules rightly refuse; fixed the test.
- An older Organisation browser test matched the text "Child" in two places (the department and the page title); made it exact. No product change.

### Not run, and why

| Not run | Why |
|---|---|
| Docker stack | No Docker daemon available |
| A real printer or PDF export | Print layout checked only through Chrome's print emulation |
| The screens against the real server in a browser | Browser tests use mocked API responses; the API was exercised by backend tests |
| Real devices | Not available |

## Slice 7: Password reset, two-factor, document uploads

**Environment:** as Slice 5 (throwaway local PostgreSQL 16, Chrome via Playwright).

| Check | Command | Result |
|---|---|---|
| Lint and format | `ruff check`, `ruff format --check`, `oxlint`, `tsc -b`, `prettier --check` | Passed (Prettier reports `SystemStatus.tsx`, which is not changed in this slice; see Slice 6 note) |
| Backend tests | `pytest --create-db` | 689 passed (68 new) |
| Frontend unit tests | `npx vitest run` | 127 passed (22 new) |
| Browser tests | `npx playwright test` | 66 passed (15 new: 5 screens at 360, 768, 1280 px) |
| Production build | `npm run build` | Succeeds |
| Pending migrations | `makemigrations --check --dry-run` | None |
| Reverse and re-apply Slice 7 migrations (accounts, core, rbac) | `manage.py migrate <app> 0002`, then `migrate` | Passed |
| Live check as restricted role `tcos_app`, real HTTP server, scratch database | scripted, 41 checks | 41 of 41 passed |

### What the tests cover

Password reset: identical answers for real and unknown accounts; e-mail as identifier; inactive accounts get nothing; token stored hashed and absent from the audit log; single use; expiry; garbage token gives the same answer as an expired one; weak password refused and link stays usable; a newer request voids older links; reset ends every session; per-account and per-IP rate limits (unknown names counted too); CSRF required; failed attempts audited; administrator-sent link goes only to the e-mail on record and never reveals a password; the old temporary-password endpoint is gone.
Two-factor: enrolment (QR, encrypted secret, nothing on until confirmed), recovery codes hashed and shown once, password-only sign-in does not give a session, replayed code refused, recovery code once only, wrong codes lock the account and a correct code cannot get in while locked, the password step alone is not counted as a success, disable and renew need password and code, required-by-role enforced in the API and cannot be switched off, administrator reset allowed for ordinary and refused for sensitive accounts, secret does not decrypt for another user or when altered.
Documents: private storage with random names and mode 600; download returns the exact bytes with attachment, nosniff and no-store; access follows the request's visibility (draft private to requester, visible to approvers after submission); anonymous and outsiders get the same 404 as a missing file; only the requester can attach and only while open, remove only while draft; blocked accounts refused; disallowed types, double extensions, wrong content (fake PDF, PNG called JPG, non-archive called DOCX, binary text), browser-declared type ignored; size limit and file-count limit; configurable types; classification checked; path traversal in names; storage keys cannot be built from anything but 32 hex; URL guessing and direct paths fail; tampered file refused and audited; missing file is a clean 404; archive hides but keeps the file; infected file refused, scanning-required refuses when unavailable; no orphan file after a database failure; unknown parent types look like missing; upload needs CSRF.
Guards: sensitive role refused for an account with a temporary password, allowed after the change; production refuses to start without or with a short `TCOS_ENCRYPTION_KEY`.
Frontend: two-factor sign-in step (code, recovery code, wrong code, expired first step), required set-up redirect, enrolment walk-through, disable with re-authentication, forgot and reset pages (token read from the address fragment and removed, mismatch refused, bad link, missing token), upload component (CSRF header, progress, server refusal with retry, offline message, nothing stored in browser storage), attachment list (download through the endpoint, refusal shown, remove, hidden when not allowed), administrator user page sends a link and offers 2FA reset only when enabled. Browser: forgot, reset, second step, 2FA set-up and attachments (long file name) fit at 360, 768 and 1280 px with touch targets of at least 44 px.

### Live check against PostgreSQL as the restricted role

A real server ran as `tcos_app` against a fresh database. Checked over HTTP: reset link read from the console e-mail, same answer for unknown names, old session dead after reset, link single-use; 2FA enrolment, second step, replay refused, recovery code once, lockout after wrong codes and administrator unlock; upload, byte-exact download with attachment and nosniff headers, a second user in another department refused with 404, anonymous refused, `.exe` and fake `.pdf` refused, 11 MB refused, traversal name stored under a random hex name inside the store, guessed `/media`, `/static` and key URLs return 404, attachments appear in the request detail without storage keys, audit shows upload, download, refusal, 2FA and reset events and contains no token, secret or recovery code, archive then download gives 404. The database role was confirmed unable to DELETE from `core_document`.

### Problems found during the slice

- A refused attempt was not audited because the audit row was written inside the transaction that the refusal then rolled back (failed reset link, failed 2FA disable). Found by tests; the audit is now written outside the rolled-back block.
- The new account endpoints had to be added to the permission-coverage test lists (public or signed-in-only by design).
- An empty `TCOS_PRIVATE_STORAGE_ROOT` in `.env` would have meant the current folder; it now falls back to the default.
- Slice 6's tests and screen for temporary passwords were replaced by the send-link flow.

### Not run, and why

| Not run | Why |
|---|---|
| Real SMTP e-mail | No mail server available; only the console and in-memory backends were exercised |
| A real ClamAV scanner | None available; the clamd client is untested and the stub path (NOT_SCANNED) is what ran |
| Real authenticator app and phone camera | Codes were generated with the same RFC 6238 algorithm in the tests; no phone scanned a QR |
| Docker stack and the new volume | No Docker daemon available |
| Confirm-reset endpoint rate limit | Not separately limited (token is 256-bit random); only the request endpoint is limited |
| The screens against the real server in a browser | Browser tests use mocked API responses |
| Real devices | Not available |

## Slice 8: Device registry, enrolment and revocation

**Environment:** throwaway local PostgreSQL 16, Chrome via Playwright.

| Check | Command | Result |
|---|---|---|
| Lint and format | `ruff check`, `ruff format --check`, `oxlint`, `tsc -b` | Passed |
| Backend tests | `pytest` | 731 passed (42 new in `test_devices.py`; existing tests updated, see below) |
| Frontend unit tests | `npx vitest run` | 132 passed (5 new) |
| Browser tests | `npx playwright test` | 72 passed (6 new: devices page and key non-extractability at 360, 768, 1280 px) |
| Production build | `npm run build` | Succeeds |
| Pending migrations | `makemigrations --check --dry-run` | None |
| Migrate from empty, reverse `accounts 0003` and `devices zero`, re-apply | `manage.py migrate ...` | Passed |
| Real Chrome signature accepted by the server's verifier | scripted | Accepted; tampered message refused; private key not exportable |
| Live check as restricted role `tcos_app`, real HTTP server, scratch database | scripted, 11 checks | 11 of 11 passed; audit chain intact (11 events) |

### What the tests cover

Registration: only Administrator registers; the Executive Director can view and revoke but not register or reactivate; anonymous refused. Enrolment code: shown once, only its SHA-256 stored, single use, expiry, wrong and expired codes give the same answer, a new code retires the old, signature by another key refused, another user cannot enrol an assigned device, invalid public key refused, failures audited. Proof: check-in renews the lease; a different key, a reused challenge, an expired challenge and an unknown device are all refused and audited; challenges are throttled. Sessions: an unregistered browser is never offline-enabled; linking a session enables it; logout keeps or clears local data as told; another user cannot link to someone's device. Revocation: ends sessions immediately and every endpoint then answers 401; needs a reason; audited with sessions ended; wipe delivered and acknowledged; lease never renewed after revocation; revoked cannot be reactivated. Suspension and reactivation: own device only; identity note required; only Administrator; never one's own device. Lease: expiry marks the device expired and orders a wipe; extension bounded to 1 to 30 days. Account events: deactivating a user revokes their devices; ending all sessions ends device sessions. Held changes: from a revoked device they are stored, not applied, and resending is harmless; an active device cannot use that route; proof, size and format are checked; the reviewer must be independent of the user, registrant and revoker; decisions need a reason, are audited and cannot be repeated; accepting does not apply anything. Frontend: register shows the code once; revoke needs a reason; reactivate hidden without permission and server refusals shown; held changes can be discarded with a reason. Browser: the devices table fits at 360, 768 and 1280 px.

### Problems found during the slice

- Suspending or revoking the device you are using ended your own session mid-request and Django raised `SessionInterrupted`. The views now clear the cookie cleanly.
- The devices table overflowed sideways at 360 px. It now uses the same stacked layout as the other tables.
- Adding the `devices` and `sync_review` modules changed the reviewed permission matrix, so the matrix, count (136) and two safety tests were updated on purpose: Administrator may write to three system modules, and device and held-change decisions are exempt from the "approve only when assigned" rule (D-091). They stay unratified.
- The old logout test expected 204; logout now returns 200 with the clear-data instruction (D-092).
- The older sign-in browser test used a loose text match that the new "Register this device" text also matched; it now matches exactly. It was flaky for that reason until fixed.
- Web Crypto does not exist on plain HTTP outside `localhost` (D-094).

### Not run, and why

| Not run | Why |
|---|---|
| A real phone, an iPhone, Windows or Mac install | No devices; the iPhone tester is not yet named (D-088) |
| Enrolment through the real screens against a real server | Screens are tested against a mocked API; the server flow was exercised over HTTP with a Python key |
| Docker stack | No Docker daemon available |

## Governance changes (D-095 to D-099)

| Check | Result |
|---|---|
| Backend: `pytest` (full suite, includes 62 new governance tests) | 791 passed |
| `ruff check`, `ruff format --check` | clean |
| `makemigrations --check` | no changes |
| Migrations: accounts 0005 and core 0004 reversed to 0004/0003 and re-applied | OK |
| Frontend: Vitest | 137 passed |
| `tsc --noEmit`, `oxlint`, Prettier | clean |
| Production build (`vite build`) | succeeds |
| Playwright (360, 768, 1280 px), all specs including new governance spec | all passed (existing 72 and 6 new); API mocked as in earlier slices |
| Permission-boundary and 2FA-reset-approval regression | covered in `tests/test_governance.py` (ED cannot approve own reset; Board representative approves the ED's; subject excluded from approving; non-assignees get 404) |
| **Not tested** | real authenticator app; live server as `tcos_app`; Docker; a real browser against the real backend for the new screens |

## Slice 9: Synchronisation server

| Check | Result |
|---|---|
| Backend `pytest` (full suite, 55 new sync tests in `test_sync.py`, `test_sync_registry.py`, `test_sync_concurrency.py`) | 846 passed |
| `ruff check`, `ruff format` | clean |
| `makemigrations --check` | no changes |
| Migration sync 0001-0002 reversed to zero and re-applied | OK |
| Covered | replay of a push; resend after a lost response; duplicate create with the same id; stale version conflict, merge and overlap, each resolution path, resolve twice, resolve someone else's; permission lost before sync; permission reduction purge; system requests never synced; protocol mismatch; blocked and expired-lease quarantine; decisions refused as online-only; audit without values; change log append-only; rate and size limits; 50 parallel devices with a concurrent puller; 5 parallel identical pushes |
| **Not tested** | a real device or browser; network loss on real hardware; the database role `tcos_app` against the new tables (ran as the test owner); Docker |


## Slice 10: Offline client

| Check | Result |
|---|---|
| `prettier --check`, `tsc --noEmit`, `oxlint` | clean |
| Vitest (whole frontend) | 153 passed in 17 files; 25 of them are new offline tests (`offline.test.ts`, `sync.test.ts`) |
| Vitest covers | encryption round trip, wrong password, record moved to another slot, tampering; lock/unlock; wrong-password delays and wipe after 10; offline period expiry erase; password change keeps data; key mismatch replaces data; reads refused while locked; **no sentinel text in any IndexedDB store, localStorage or sessionStorage**; request create/edit/submit queuing and coalescing; refusal to edit submitted or other people's requests; sync: offline sends nothing, reconnect sends once, lost response resends the same mutation ids, refused change kept as an issue and not resent, unsent local edit not overwritten by server copy, revoked device wipes and tells the server, 401 and 426 handling, nothing happens while locked |
| Playwright offline suite (`playwright.offline.config.ts`, production build, 360 px and 1280 px, 10 tests) | 10 passed |
| Playwright covers | the acceptance case (register device, sign in, go offline, fill a request, status shows "Offline · Pending changes (2)", reload offline, unlock with password, request still there, reconnect, it is sent once and shows as synced, history shows it); sentinel scan of localStorage, sessionStorage, cookies, Cache API and every IndexedDB store; lost response gives no duplicate; inactivity lock then wrong and right password; revoked device erases local data; service worker cache holds no `/api/` response; no sideways scroll with the longest status label at 360 px |
| Existing Playwright suite (360/768/1280) | 78 passed (API mocked as in earlier slices) |
| Found by these tests and fixed | the status pill pushed the user name off the top bar at 360 px and caused sideways scroll; a full page reload while offline correctly lands on the lock screen (tests navigate inside the app) |
| Backend | unchanged in this slice; not re-run for this slice |
| **Not tested** | a real iPhone or Android browser; Safari storage eviction; real network loss; the real Django server from the browser (the fake server only models the API shapes); two devices conflicting in a browser; storage-full in a browser; two tabs racing for the sync lock; upgrade of an older local database; Docker |

## Slice 11: Offline approval and financial controls

| Check | Result |
|---|---|
| Backend `pytest` (full suite, from the migrations, including 29 new tests in `test_slice11.py`) | 874 passed |
| `ruff check`, `ruff format --check`, `makemigrations --check` | clean / clean / no changes |
| Migration `devices.0002` (applied_at on held changes) reversed to 0001 and re-applied | OK |
| Frontend: `tsc`, `oxlint`, Vitest | clean; 154 passed (1 new: held-change inspection and refusal) |
| Playwright existing (360/768/1280) and offline suites | 78 passed; 10 passed |
| Proved by the new backend tests | 12 forged forms of a decision in a push each answered REQUIRES_ONLINE with nothing stored; a device cannot send an approver, number, risk level or status; an offline-created request reaches APPROVED only through two real online approvals by the server-chosen approvers; the requester (even holding an approver role) cannot review, approve or reject it; a hierarchy change while a submit is queued changes the approver and the old approver cannot decide; approvers are notified and history/audit say "via offline sync"; any amount is HIGH while limits are unratified, and the tiers apply once ratified; a HIGH decision is refused with no recent re-authentication, accepted after `/auth/reauth/`, refused again after the window, configurable, and one person's confirmation does not help another; failed and successful re-authentication audited; pending-only test model is created pending, cannot be made final from a device by any of 7 field forms, is editable only while pending, can be approved only by someone else, and the database refuses a final record with no approver or self-approved; held changes: accept in order applies through the push rules, out of order / inactive user / held decision stay held with a plain reason, empty reason refused, device owner cannot review, discard audited, repeat decision refused |
| Existing tests changed | tests that exercise workflow now run with the TZS tiers treated as ratified in memory (`conftest.py`), because the provisional-limits rule is now tested on its own; two Slice 8 tests about accepting held changes were rewritten for D-110; the Slice 9 forged-push test now expects REQUIRES_ONLINE |
| **Not tested** | the authenticator-code path of high-risk re-authentication end to end; a browser against the real server for any of this; real devices; Docker; the Slice 12 blockers |

## Slice 12: Full verification

Environment: Linux container, PostgreSQL 16 (local cluster, not the Docker image), Python 3.13, Node, Chrome 1280/768/360 px through Playwright. Date of the runs: 2026-12-01. **No Docker daemon was available, so `docker compose` was never run in this environment.**

### Commands and results

| Command (from `backend/` unless stated) | Result |
|---|---|
| `pytest --create-db -q` (database created fresh from the migrations only) | **898 passed**, 0 failed, 111.9 s |
| `ruff check .`, `ruff format --check .`, `python manage.py makemigrations --check --dry-run` | clean, clean, no changes |
| `python manage.py migrate` on an empty database | applies every migration, including `core.0005` |
| `pip-audit` | first run: vulnerable `cryptography` 46.0.3; **fixed by pinning 50.0.2**; second run: no known vulnerabilities |
| `npm audit` (`frontend/`) | 0 vulnerabilities |
| `npx prettier --check src`, `npx tsc --noEmit -p .`, `npx oxlint`, `npm run build` | clean; build succeeds |
| `npx vitest run` | **160 passed** |
| `npx playwright test` (360/768/1280, API mocked) | **78 passed** |
| `npx playwright test -c playwright.offline.config.ts` (production build) | **10 passed** |
| `scripts/persistence_check.sh "service postgresql restart"` | row created, database service restarted, row still present; migrations intact |
| `DJANGO_SETTINGS_MODULE=config.settings.prod python manage.py check --deploy` (all required settings given) | only two warnings: HSTS include-subdomains and HSTS preload, left off on purpose (ADMIN_SETUP section 14) |

**Failures during the work, all fixed:** `cryptography` vulnerabilities (upgraded); 3 settings tests failed after production began requiring the virus scanner (test environment lacked the new setting; fixed, and two tests added proving production refuses to start without it); the storage-full test exposed a real defect (a queued change left with no local copy; fixed, D-114). **Failures remaining: none in the runs above.** Note: the one test that talks to a real ClamAV daemon (`test_against_a_real_clamav_daemon`) is skipped when no daemon is listening on 127.0.0.1:3310. It was **skipped in the 898-test full run** and was run separately afterwards with a daemon loaded with test signatures: `pytest tests/test_file_encryption.py` gave 20 passed, 0 skipped.

### CLAUDE.md section 8: where each item is tested

| Item | Tested by |
|---|---|
| Account creation | `test_accounts_users.py`, `test_users_api.py`, `create_initial_admin` |
| Login / logout, lockout, no account enumeration, rate limits | `test_accounts_auth.py`, `test_accounts_sessions.py` |
| Password reset | `test_password_reset.py` |
| Two-factor | `test_two_factor.py` |
| Permissions for every role, negative cases, several roles | `test_rbac_engine.py`, `test_rbac_scopes_api.py`, `test_rbac_seed.py`, `test_rbac_management.py`, `test_rbac_view_coverage.py` (every view carries the permission class) |
| Department restrictions | `test_rbac_scopes_api.py`, `test_org_*` |
| Approval workflows, self-approval prevention, concurrency | `test_approvals_workflow.py`, `test_approvals_sensitive.py`, `test_approvals_concurrency.py`, `test_slice11.py` |
| Audit logging and immutability | `test_audit_core.py`, `test_audit_events.py`, `test_audit_api.py` (database trigger refuses UPDATE/DELETE/TRUNCATE; restricted role) |
| Mobile responsiveness | Playwright at 360/768/1280 (78 tests): no sideways scroll, menus, print layout |
| Database persistence (restart) | `scripts/persistence_check.sh` (above), and the backup/restore test |
| Uploads private, checked, encrypted, scanned | `test_documents.py`, `test_file_encryption.py` (real clamd) |

### HYBRID_ARCHITECTURE.md section 13: where each item is tested

| Required test | Result | Where |
|---|---|---|
| Disconnection during data entry | Tested | Playwright offline suite (fill form offline, reload, unlock, still there) |
| Reconnection and sync, resume after interruption | Tested | offline Playwright; `sync.test.ts`; `test_sync.py` |
| Duplicate prevention (replay, lost response, same client id) | Tested | `test_sync.py`, `test_sync_concurrency.py`, Playwright "lost response" |
| Conflicting updates, merge of non-overlapping fields, resolution paths | Tested at the API; **not two devices in a browser** | `test_sync.py` |
| Device loss and revocation (sessions end, refused, wipe, held, lease expiry) | Tested | `test_devices.py`, `test_sync.py`, Playwright "revoked device erases" |
| Encryption at rest (no plaintext in localStorage, sessionStorage, cookies, Cache API, IndexedDB) | Tested in Chrome | offline Playwright; `offline.test.ts` |
| Inactivity lock, wrong-password delay and wipe | Tested | `offline.test.ts`, Playwright |
| Permission change while offline | Tested | `hybrid.test.ts`, `test_sync.py` |
| Offline approvals blocked; never auto-approved | Tested | `test_slice11.py` (12 forged forms) |
| Separation of duties for offline-created requests | Tested | `test_slice11.py` |
| Concurrent load | Tested at 50 parallel devices against PostgreSQL, no loss or duplicates | `test_sync_concurrency.py` |
| Ordering (no skipped change) | Tested | `test_sync_concurrency.py` (gapless order) |
| Upgrade of an old local database keeps pending changes | **Tested in this slice** (jsdom/fake IndexedDB, with a test migration) | `hybrid.test.ts` |
| Storage quota | **Tested in this slice** (simulated quota error; real full disks vary by browser) | `hybrid.test.ts` |
| Backup then restore, then devices resync | **Tested in this slice** with the real scripts | `test_backup_restore.py` |

### Security review (developer's own; no external tester)

* **Permission class on every view:** checked by `test_rbac_view_coverage.py`; the only open endpoints are login, two-factor step, password forgot/reset, CSRF, health, and the device challenge/check-in/quarantine-send calls (the device's signature is the credential). Reviewed by listing every route.
* **Secrets:** a search of tracked files found no secrets (one test password in a test file). `.env` is not tracked. The server refuses to start without a secret key, allowed hosts, an encryption key and a virus scanner.
* **Production settings:** DEBUG off, secure and HttpOnly cookies, HTTPS redirect, HSTS one year, security headers: `check --deploy` shows no errors (two opt-in warnings).
* **Audit trail and logs:** tests prove secret-looking fields are redacted from audit events at any depth and that a failed sign-in is recorded without the password (`test_audit_core.py`, `test_audit_events.py`). **Application log files were not searched for sensitive data**, and no test proves it; treat as unverified.
* **Uploads:** stored outside web-served folders, encrypted, served only through permission-checked endpoints, content-type sniffed, scanned.
* **Dependencies:** pip-audit and npm audit clean after the upgrade (D-115).
* **Not done:** third-party penetration test; load test beyond 50 parallel devices; review of the Docker images and proxy configuration (no Docker here); fuzzing.

### Not tested, and why (honest list)

* **Real iPhone/iPad Safari, real Android, Firefox, Edge:** no such devices here. Safari storage eviction, home-screen install, and the absence of background sync on iOS are described but **untested**. The Executive Director must name a person to test.
* **Docker Compose:** no Docker daemon; compose files were not run in this slice (owner confirmed the Slice 0 run earlier).
* **A real browser against the real Django server:** the browser suites use a stateful fake API; the real API is tested separately in pytest. The join between them is untested.
* **Two devices conflicting in two browsers at once**, two tabs racing for the sync lock, real network loss (offline mode of the test browser only).
* **E-mail through a real SMTP server**, authenticator-code path of high-risk re-authentication end to end.
* **Restore on the real server or Docker images**; off-site copy (not set up).
* **ClamAV with the full signature set;** only test signatures.
* **Database-level encryption at rest:** not provided by the application (needs disk encryption).

## Slice 12b: owner rules (2026-12-03)

| Command | Result |
|---|---|
| `pytest --create-db -q` (fresh database from migrations) | **919 passed, 1 skipped** (the real-ClamAV test, skipped because no daemon was running; it passed in Slice 12 with a daemon) |
| `ruff check .`, `ruff format --check .`, `makemigrations --check` | clean |

New file `tests/test_slice12b.py` (17 tests): HR has no user/role/device/audit permissions and gets 403 on the user list, roles, reset links and device review over the API; the migration removes the old HR grant and reverses; the Independent Auditor role is seeded narrow and requires 2FA; an auditor can review a held change but not one from their own device; a figure's independent reviewer may be an auditor but not the person who changed the number, and never the Executive Director; an accepted held change belongs to the original author and the audit names original author, approver and applier separately (also for refused applies and discards); donor rules by permission (own-data donor exempt; finance, user management, audit, export or administration permissions require 2FA; role name irrelevant; a donor gaining a permission later becomes subject). Existing tests changed for the new rules: HR user-list and role-read expectations (now 403), role count 11 to 12, seed matrix.

Not run in 12b: frontend and Playwright suites (no frontend code changed since Slice 12). Not tested: the ED-reset-by-Board-representative rule was tested in Slice 7 and not changed. **Not built:** second approver for high-risk held changes; audit-coverage test for D-119.

## Interface restyle (2026-12-03 and 12-04)

Two passes. First the Home's logo and website colours; then, at the owner's request, the visual language of a design mock-up the owner supplied (warm near-black sidebar, cream pages, serif headings and figures, rounded cards, orange-red accent). Only the look was taken from the mock-up: its structure, sample numbers, "design preview" wording and charts were not (the system shows no invented data). Fonts (Fraunces for headings and figures, Manrope for text) and the Lucide icons are bundled with the app, so nothing is fetched from outside and it works offline. Orange is darkened to `#d23a24` for text and buttons (4.8:1 white on orange, 4.6:1 on the cream page); `#dc412a` is decoration only.

Changes beyond colour: sign-in, password reset and forgot-password pages share a two-panel frame (identity on the left on wide screens, form on the right; a compact brand block on phones); the menu is grouped (Workspace, Administration, Departments) with an icon on each entry; dashboard figure cards carry an icon and an amber "reference figure" label. No menu entry, label or feature was added or removed.

Results: `tsc`, `oxlint`, `prettier` clean; Vitest 160 passed; Playwright responsive suite 78 passed; Playwright offline suite 10 passed on three consecutive runs. Screenshots were checked by eye for sign-in (1280), dashboard (1280), user list and phone menu (360). Not checked by eye: the other screens (approvals, organisation, devices, roles, audit, account), tablet width, and the printed layout; their automated tests pass.

Found and fixed: the offline tests' sign-in helper treated the sign-in page's own heading as proof of being signed in, so it sometimes moved on before login finished. It passed only by timing; the restyle changed the timing and exposed it. The helper now waits for the signed-in layout. This was a test fault, not a product fault.

## Slice 13: Child profiles and social welfare (2026-12-20)

* Backend: `pytest` 951 passed, 1 skipped (real ClamAV daemon absent). `tests/test_slice13.py`: 27 tests (tiers, negative access, append-only triggers, approvals, self-approval refusal, view auditing, no names in audit).
* `ruff check` and `ruff format --check` clean; `makemigrations --check` clean; migrations forward, backward (children to zero, rbac 0005) and forward again on an empty database.
* Frontend: Vitest 164 passed (3 new in `features/children`); `tsc --noEmit` and oxlint clean; Playwright 78 passed; offline 10 passed. The offline suite caught a 360px overflow from the earlier top-bar change; fixed and re-run.

## Slice 14: Medical (2026-12-20)

* Backend: `pytest` 970 passed, 1 skipped (no real ClamAV daemon). `tests/test_slice14.py`: 19 tests (only the medical key opens a record; every other role refused; view audited without names or clinical text; versioned summary; validation; corrections; database refuses UPDATE/DELETE on clinical entries; medicine stop once; due list clears when done; document policy; child-sensitive sync policy).
* `ruff check`, `ruff format --check` clean; `makemigrations --check` clean; migrate forward, `medical` to zero, forward again on an empty database.
* Frontend: Vitest 167 passed (3 new); `tsc --noEmit` and oxlint clean; Playwright 78 passed; offline 10 passed. `App.test.tsx` now uses Education as the "not yet available" example because Medical is built.

## Slice 15: Education (2026-12-20)

* Backend: `pytest` 989 passed, 1 skipped (no real ClamAV daemon). `tests/test_slice15.py`: 19 tests (education key; Executive Director read-only; welfare, medical, safeguarding, admin, HR, finance refused; view audited without names; enrolment rules; ending and moving school; unique school names; score, term and attendance validation; newest attendance wins; database refuses UPDATE/DELETE on results and attendance and DELETE on enrolments; versioned summary; attention list; document policy; sync policies).
* `ruff check`, `ruff format --check` clean; `makemigrations --check` clean; migrate forward, `education` to zero, forward again on an empty database.
* Frontend: Vitest 170 passed (3 new); `tsc --noEmit` and oxlint clean; Playwright 78 passed; offline 10 passed. `App.test.tsx` now uses Financial Management as the "not yet available" example.

## Education changes and Slice 16: Finance (2026-12-20)

* Backend: `pytest` 1023 passed, 1 skipped (no real ClamAV daemon). New or changed: `tests/test_slice15.py` (26: welfare read-only; grade scale rules, versions, history preserved, server-computed grade, score and maximum validation, protected bands, assessment types) and `tests/test_slice16.py` (27: access by role; accounts and categories; income; payment is only a request until approved; requester cannot approve; rejected posts nothing; no negative balance including at approval time; transfers; reversals once only, never of a reversal, never overdrawing; risk HIGH until ratified, then tiers, payroll always high; database refuses ledger UPDATE/DELETE; closing accounts; summary; filters; export audited and formula-safe; receipts policy; dashboard totals; sync policies).
* `ruff check`, `ruff format --check` clean; `makemigrations --check` clean; migrate forward, `finance` to zero, `education` to 0002, `rbac` to 0006, forward again on an empty database.
* Frontend: Vitest 175 passed (education 4, finance 4 new); `tsc --noEmit` and oxlint clean; Playwright 78 passed; offline 10 passed. `App.test.tsx` now uses Project Management as the "not yet available" example.
* Note for readers of the tests: the test suite treats TZS limits as ratified in memory unless a test is marked `unratified_limits` (Slice 11); the finance test for the provisional rule is marked that way.

## Owner approval decisions (2026-12-20)

* Backend: 1045 passed, 1 skipped (no ClamAV daemon). New tests: income verification, grade-scale approval, delegation tiers, out-of-budget, Board-only activation, Finance Approver role. A flaky one-byte check in `test_file_encryption` was fixed (a random byte could appear in the ciphertext).
* Frontend: Vitest 177 passed; tsc and oxlint clean. Playwright 78 passed; offline 10 passed.
* Migrations: rbac 0008, approvals 0005, education 0005 forward/back/forward on an empty database; `makemigrations --check` clean.

## Slice 17: Human Resources (2026-12-21)

* Backend: 1066 passed, 1 skipped (no ClamAV daemon). New file `tests/test_slice17.py` (21 tests): permissions for every non-HR role, two tiers, audit without values, leave routing/self-approval/balances/rejection/cancel, validation, no-delete trigger, documents.
* Frontend: Vitest 181 passed; tsc and oxlint clean. Playwright 78 passed; offline 10 passed.
* ruff format/check clean; `makemigrations --check` clean; hr migrations 0001/0002 forward, back to zero, forward on an empty database.

## Governance decisions of 2026-12-21

* Backend 1076 passed, 1 skipped (no ClamAV daemon). New: termination approval (ED; Board representative route for the ED; rejection; direct endings), leave cycles and calendar-day counting, statutory floor, TZS approving authority/date, tests that unratified limits stay inactive.
* Vitest 183 passed; tsc, oxlint clean; Playwright 78 + offline 10; migrations (hr 0003, approvals 0006) back/forward on an empty database; `makemigrations --check` clean; ruff clean.

## Slice 18: Procurement and Stores (2026-12-22)

* Backend 1101 passed, 1 skipped (no ClamAV daemon). New `tests/test_slice18.py` (25): permissions, issue/return/adjustment rules, append-only ledger and no-delete triggers, requisition approval and self-approval, price tolerance, raiser/orderer/receiver separation, partial and over-receipt, cancellation rules, documents.
* Vitest 187 passed; tsc and oxlint clean; Playwright 78 passed (one e2e navigation test now uses Donor Management as the not-yet-built example); offline 10 passed.
* Migrations stores 0001-0002 and procurement 0001-0003 back to zero and forward again on an empty database; `makemigrations --check` clean; ruff clean.

## Procurement decisions and Slice 19: Donors (2026-12-23)

| Check | Result |
|---|---|
| Backend suite | 1135 passed, 1 skipped (no ClamAV daemon) |
| New backend tests | `test_slice18b.py` (17: quotation tiers, splitting, tolerance and exception approval, PO payment rules, role conflict), `test_slice19.py` (12: permissions, privacy, consent, pledges, restricted gifts, Finance confirmation) |
| Vitest | 190 passed |
| Playwright desktop/tablet/phone | 78 passed |
| Playwright offline | 10 passed |
| ruff format and check, tsc, oxlint, prettier, production build | clean |
| `makemigrations --check` | no changes |
| Migrations (donors, procurement 0004–0005, finance 0003) | down and up again on a scratch database: OK |
| Not tested | No Playwright specs for the Procurement, Stores, Donors or payment screens; no checks at 360/768/1280 by eye; no real-phone test; Board-ratified delegation route with a PO exception step (the ED-only fallback is tested) |

## Slice 20: Projects (2026-12-29)

| Check | Result |
|---|---|
| Backend suite | 1149 passed, 1 skipped (no ClamAV daemon) |
| New backend tests | `test_slice20.py` (14: access, validation and audit privacy, start and closure approval, refusal, milestones, hold and notes, protection triggers, Finance project tagging with reversals, dashboard count) |
| Fixed | Two HR leave tests broke on the calendar (a leave week straddled the test employee's 15 January cycle end); the helper now picks a week inside one cycle |
| Vitest | 192 passed |
| Playwright desktop/tablet/phone | 78 passed |
| Playwright offline | 10 passed |
| ruff, tsc, oxlint, prettier, production build, `makemigrations --check` | clean |
| Migrations (projects 0001–0002, finance 0004) | down and up on a scratch database: OK |
| Not tested | No Playwright spec for the Projects, Procurement, Stores, Donors or payment screens; no visual check at 360/768/1280; no real-phone test |
| Environment note | The working folder was rebuilt from the Slice 19 zip, so the git history of earlier slices is not in this copy |
