# Decisions

Living record of architecture and process decisions. Newest at the bottom.

## Slice 0

### D-001 Django 5.2 LTS
Chosen for long-term security support, which suits an institutional system that will be maintained for years by a small team. Pinned in `backend/requirements.txt`.

### D-002 oxlint instead of ESLint
The Vite React-TypeScript template ships with `oxlint` and TypeScript 7. ESLint with typescript-eslint was not adopted to avoid compatibility risk with the new TypeScript. `npm run lint` runs oxlint; `npm run typecheck` runs the TypeScript compiler. Revisit if a rule we need is missing.

### D-003 Auth, sessions and admin are NOT installed in Slice 0
`django.contrib.auth`, `sessions` and `admin` are deliberately absent from `INSTALLED_APPS`. Changing `AUTH_USER_MODEL` after the first auth migration has been applied is painful and error-prone, so Slice 1 installs them together with the custom `User` model. As a result, Slice 0 migrations only create the `contenttypes` tables.

### D-004 Deny by default
`REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]` is `apps.core.permissions.DenyByDefault`. A view that forgets to declare permissions returns 403 instead of exposing data. Public views (health, CSRF) declare `AllowAny` explicitly. Slice 2 replaces the default with the central RBAC engine.

### D-005 JSON-only API, consistent error envelope
No browsable API in any environment. All errors use `{"error": {"code", "message", "details"}}`. `details` is populated only for validation errors.

### D-006 CSRF cookie is readable by JavaScript
`CSRF_COOKIE_HTTPONLY = False` so the single-page app can send the token in the `X-CSRFToken` header (standard Django pattern for SPAs). The session cookie added in Slice 1 will be HttpOnly. No tokens are stored in `localStorage`.

### D-007 Same-origin API through a proxy
The browser talks to one origin. In development Vite proxies `/api` to Django; in production the web server will do the same. This avoids CORS entirely and keeps cookies same-origin.

### D-008 Production settings fail closed
`config.settings.prod` refuses to start without a 50+ character `DJANGO_SECRET_KEY` and a non-empty `DJANGO_ALLOWED_HOSTS`. `wsgi.py` and `asgi.py` default to production settings so a misconfigured deployment cannot silently run with development settings. HTTPS redirect is on by default, with only the health endpoint exempt so container health checks work over the private network.

### D-009 Health endpoint logs the error type only
Failed probes log `OperationalError`-style type names, not tracebacks, because tracebacks include database host, port and user and probes run every few seconds. Verified in tests and against a real database outage.

### D-010 Browser tests may use an installed Chrome
Playwright's Chromium download was blocked in the build environment. `playwright.config.ts` accepts `PLAYWRIGHT_CHROME_PATH` to use an installed Chrome. The default (no variable set) is Playwright's own Chromium, unchanged.

### D-011 Neutral commit identity
The repository uses the placeholder identity `TCOS Development <tcos-dev@example.invalid>`, not a personal name or email. Replace with Tuleeni's institutional identity when the repository is created under the organisation's account. Commits made with AI assistance carry a `Co-Authored-By` trailer for transparency; these can be dropped if the institution prefers.

## Owner decisions and hybrid architecture

### D-012 English only (owner decision)
The interface is English only. No translation framework is needed. Dates and times display in Africa/Dar_es_Salaam; currency is TZS.

### D-013 Users may hold several roles (owner decision)
A user may hold more than one role. Effective permission is the union of all active roles, using the widest scope per (module, action). Slice 2 tests must cover multi-role users, including a role limited to one department combined with a broader role.

### D-014 Hybrid cloud and offline architecture adopted as a design (pending detail confirmation)
TCOS is a hybrid system: one central cloud PostgreSQL database, with an installable web app (PWA) that works through internet interruptions using encrypted local storage and later synchronisation. Full design, threat model and test plan: `docs/HYBRID_ARCHITECTURE.md`. A native app is not planned for Phase One. **Design only: nothing is implemented yet.** Implementation is Slices 8 to 11.

### D-015 Sync-ready conventions apply from Slice 1
Offline support cannot be bolted on at the end without rework. Synced models use client-generated UUIDs, a `version` column, `updated_at`/`updated_by`, archival instead of deletion, and service-layer writes that can append to the change log (CLAUDE.md rule 12).

### D-016 Approval decisions are online-only (proposed, stricter than the requirement)
The requirement says high-risk approvals must be verified online. The proposed rule is that **all** approve, reject and review actions are online-only, because it is simpler to reason about and cannot be bypassed. The owner may relax it for low-risk request types (D-H3).

### D-017 Slice renumbering
New slices: 8 device registry, 9 sync server, 10 offline client, 11 offline approval and financial controls. Full verification and handover moves from Slice 8 to Slice 12 and now includes all hybrid tests.

### D-018 Document uploads are online-only in Phase One
Offline file handling multiplies the encrypted-storage and quota problems. Offline submissions needing a document are completed online.

## Hybrid decisions resolved (2026-11-20)

The values are in `docs/HYBRID_ARCHITECTURE.md` section 14. Summary:

### D-019 Offline policy decisions
No `CHILD_SENSITIVE` data cached on devices (D-H1); 7-day offline lease (D-H2); approval decisions online-only for every request type (D-H3). All three are the owner's acceptance of the proposals.

### D-020 Provisional TZS risk tiers (D-H4, builder's proposal)
LOW up to TZS 200,000; MEDIUM 200,001 to 2,000,000; HIGH above 2,000,000; payroll, staff loans, bank or payee changes, asset disposal and write-offs, and donor refunds are always HIGH. These were chosen without knowing the home's real spending pattern. They are configuration, and **must be ratified by the Board or Executive Director** before Slice 11 is signed off.

### D-021 Devices in use (D-H5, owner)
Windows and Mac computers, Android phones and iPhones. iOS storage limits and the lack of background sync are documented in the hybrid design. Real-iPhone testing is required and has not been done.

### D-022 Device management and lock policy (D-H6 to D-H8, builder's decision)
Lock after 5 minutes of inactivity on devices holding offline data. Administrator registers devices; Administrator and Executive Director revoke; users may suspend their own devices. Changes from a revoked device are quarantined, reviewed by someone other than the device's user, and never auto-applied.

### D-023 "Sign out other devices" is a Phase One feature (owner)
Built in Slice 1 on the account page.

## Slice 1

### D-024 Lower-case CHECK constraints instead of `citext`
Usernames and emails are normalised to lower case in code and the database enforces it with `CHECK (col = lower(col))` plus unique constraints. This avoids depending on a PostgreSQL extension and gives case-insensitive uniqueness that holds even if code is bypassed (tested).

### D-025 `is_active` is derived, not stored
`is_active` is a property of `status == ACTIVE`. One source of truth means an account can never be "ACTIVE" and "inactive" at once.

### D-026 Lockout is derived from `login_attempt`
5 failed attempts for a username within 15 minutes blocks that username; 30 failures per IP address blocks the address. Blocked attempts are recorded but **not counted**, so an attacker cannot keep someone locked out forever by hammering the form. The unknown-user and known-user responses are byte-identical, so the form does not reveal which usernames exist. A successful sign-in or an administrator reset (`lockout_reset_at`) clears the count. `X-Forwarded-For` is ignored unless `TCOS_TRUSTED_PROXY_COUNT` is set (production behind a proxy), otherwise the client could pick its own IP.

### D-027 Session timeouts and server-side revocation
Idle timeout 30 minutes, absolute timeout 12 hours, both enforced by the server. Sessions are database-backed and mirrored in `user_session`, so any session can be ended instantly and the old cookie then stops working (tested by replaying a stolen cookie). Changing the password ends all other sessions. This idle timeout is separate from the 5-minute offline lock in D-022.

### D-028 A new sign-in always rotates the session key
Found by a test: Django's `login()` keeps the same key when the same user signs in again while already signed in. Slice 1 always starts a fresh session, which also prevents session fixation.

### D-029 `session_key` stored in plain text in `user_session`
It is the same value already held in `django_session`, so storing it adds no exposure, and it is needed to end a session. It is never returned by the API. Slice 8 may revisit this when devices are linked.

### D-030 First administrator: superuser flag replaced by the role (done in Slice 2)
Slice 1 set `is_superuser` because no roles existed. From Slice 2 `create_initial_admin` assigns the **Administrator role** and no longer sets the flag. The flag is kept on the table but **grants nothing**; the engine ignores it. The Slice 2 migration gives the Administrator role to any existing superuser. The command still refuses to run once users exist unless `--force` is given, and has no default credentials.

### D-031 Department and position links (department pulled forward to Slice 2)
Department-scoped access cannot be built or tested without a department, so Slice 2 adds a **minimal** `Department` (id, code, name, is_active) and `user.department` (primary department). Slice 4 adds hierarchy, heads, positions and staff assignments on top. `position_id` stays in Slice 4. No departments are seeded (no invented data); until Slice 4 they can only be created from the Django shell.

### D-032 Docker per-slice updates
Compose project name pinned to `tcos` so the database volume is never orphaned by renaming the folder. The frontend reinstalls packages only when `package-lock.json` changes (`npm install`, not `npm ci`, because `npm ci` cannot delete a Docker volume mount). **Not yet tested in Docker.**

### D-033 Prettier style file
`frontend/.prettierrc.json` records the existing code style (no semicolons, single quotes, 100 columns). Prettier is not a project dependency yet; the file only prevents accidental restyling by someone who runs it.

## Slice 2: roles, permissions and scoped access

### D-034 Default grants per role (PLEASE REVIEW AND CORRECT)

These are my proposal, not facts about how Tuleeni works. Every cell is editable on the **Roles and permissions** screen, and tests lock the defaults (`test_default_grants_match_the_reviewed_matrix`). Letters: **V** view, **C** create, **E** edit, **D** delete, **A** approve, **R** reject, **X** export, **M** manage users. Scope in brackets: *all*, *dept* (department), *own* (created by me), *assigned* (assigned to me).

| Role | Default grants |
|---|---|
| Board Member | Institutional Administration: V (all); Financial Management: V (all); Project Management: V (all); Donor Management: V (all); Reports and Analytics: VX (all); Approval Centre: VAR (assigned); Approval Centre: C (own) |
| Executive Director | Institutional Administration: VCE (all); Social Welfare Management: V (all); Child Profile Management: V (all); Education Management: V (all); Financial Management: VX (all); Project Management: V (all); Human Resources: V (all); Procurement: V (all); Stores and Inventory: V (all); Donor Management: V (all); Reports and Analytics: VX (all); Approval Centre: V (all); Approval Centre: AR (assigned); Approval Centre: C (own); Audit Log: V (all); Users, Roles and Permissions: V (all) |
| Administrator | Institutional Administration: VCED (all); Approval Centre: V (all); Audit Log: V (all); Users, Roles and Permissions: VCEDM (all) |
| Social Welfare Officer | Social Welfare Management: VCE (all); Child Profile Management: VCE (all); Approval Centre: VAR (assigned); Approval Centre: C (own) |
| Education Officer | Child Profile Management: V (all); Education Management: VCE (all); Approval Centre: VAR (assigned); Approval Centre: C (own) |
| Medical Officer | Child Profile Management: V (all); Medical Management: VCE (all); Approval Centre: VAR (assigned); Approval Centre: C (own) |
| Finance Officer | Financial Management: VCEX (all); Procurement: V (all); Donor Management: V (all); Reports and Analytics: VX (all); Approval Centre: VAR (assigned); Approval Centre: C (own) |
| Project Manager | Financial Management: V (dept); Project Management: VCE (all); Donor Management: V (all); Reports and Analytics: V (all); Approval Centre: VAR (assigned); Approval Centre: C (own) |
| Storekeeper | Procurement: V (all); Stores and Inventory: VCE (all); Approval Centre: VC (own) |
| Procurement Officer | Procurement: VCE (all); Stores and Inventory: V (all); Approval Centre: VAR (assigned); Approval Centre: C (own) |
| HR Officer | Human Resources: VCEX (all); Approval Centre: VAR (assigned); Approval Centre: C (own); Users, Roles and Permissions: V (all) |

Principles behind them:
- **No blanket access.** The Administrator is broad only over system modules (users, administration, audit) and cannot see welfare, medical or financial records or approve anything.
- **Medical records are read only by the Medical Officer.** Even the Executive Director has no medical access by default. Child profiles can be read by the roles that need them.
- **Anyone may raise and see their own requests** (Approval Centre: create and view, own). Roles that head a function may decide requests *assigned* to them. Who is assigned is decided by the approval chain in Slice 5, and a person can never decide their own request.
- **Finance Officer, not the Administrator, handles money.** Project Manager sees finance only for their own department.

Questions for you: Should the Executive Director see medical records? Should the Administrator see the audit log (it can only view it)? Should the Board see child profiles or only reports? Who besides Finance may export?

### D-035 Scopes are cumulative
ALL covers everything; DEPARTMENT covers the user's department plus anything assigned to or created by them; ASSIGNED covers assigned plus own; OWN covers what the user created or is the subject of. A role has **one** scope per permission (the schema's unique row), so cumulative scopes let an approver have "assigned" and still see their own requests. A department-limited role assignment confines every grant of that role, even an ALL grant, to that department. Several roles combine by union.

### D-036 Out-of-scope records answer 404, not 403
A person who may not see a record cannot tell whether it exists. Listing and fetching are filtered by the same engine function, and a test checks that the filter and the single-record check agree for every scope.

### D-037 No self-escalation, and lock-out guards
Nobody can assign a role to themselves, change or remove their own assignments, or change the permissions, name, status or existence of a role they currently hold. The Administrator role must always keep "Manage Users on Users (All)", cannot be deactivated or deleted, and its last working holder cannot be removed. Built-in roles cannot be deleted; a role that was ever assigned cannot be deleted (deactivate it).

**Known limit, not solved here:** two administrators acting together can still hand out powerful roles to each other's chosen people. Slice 3's audit log makes it visible. Whether granting sensitive roles should need a second person's approval through the Approval Centre (Slice 5) is for you to decide.

### D-038 Role changes apply on the very next request
Nothing about permissions is cached across requests. Access is computed once per request. Removing a role, expiring one or editing a matrix is effective immediately for everyone, including people already signed in (verified live: a signed-in user lost an action without signing in again).

### D-039 Revoking keeps history
Removing a role from a person sets `revoked_at` and keeps the row. Uniqueness applies only to live assignments, so a role can be granted again later.

### D-040 `is_superuser` grants nothing
No hidden super-powers. Access comes only from roles and record grants.

### D-041 Seeding is safe to repeat
Permissions, the 11 roles and their default grants are created by a data migration and by `manage.py seed_rbac`. Re-running creates only what is missing and never overwrites a role you have edited. Adding a module later means adding it to `apps/rbac/constants.py` and re-running the command.

### D-042 A test fails if a view forgets its permissions
`test_rbac_view_coverage` scans every URL. Each must be a DRF view that declares a permission policy; RBAC views must name their module; the only open views are the allow-listed ones (health, CSRF, sign-in). The default permission class is the central engine, which denies any view with no module.

### D-043 Test-only models
Department, own and assigned scope tests use a small test-only app (`tests/rbac_testapp`, `tests/settings_test.py`) because no real record types exist until Phase Two. It is never installed in the real settings.

## Slice 3: audit log

### D-044 Sensitive role grants go through the Approval Centre (owner decision)
Granting a sensitive role will need a second person's approval, handled by the Approval Centre. Decided by the owner ("Yes, use the Approval Centre"). It is built in Slice 5, when the Approval Centre exists. Until then role assignment stays direct, with the self-escalation guards from D-037, and every assignment is audited.

### D-045 The audit log cannot be changed, in three layers
1. The application: the model refuses to save over an existing row, delete, or use the bulk queryset methods; rows are only added through `audit.service.record`.
2. The database: a trigger raises on UPDATE and DELETE (per row) and on TRUNCATE, for every role including the owner.
3. The restricted database role the server runs as has only SELECT and INSERT on the audit table (D-048).

### D-046 Tamper-evident hash chain is included (closes SCHEMA 9.5)
Each event stores the hash of the one before it and its own hash over its content. `manage.py verify_audit_chain` and `audit.service.verify_chain()` detect an edited, removed or reordered event. A write lock serialises inserts so the chain has one order. Limit, stated plainly: someone with full database superuser access could rewrite the whole chain consistently. The defence is to keep the head hash (printed by the command) somewhere off the server, for example in the monthly report to the board.

### D-047 The change and its audit event commit together
Every audited action runs in one transaction with its audit event. If the event cannot be written, the change is rolled back. The system never records a change without its evidence, and never loses the evidence of a change.

### D-048 The server runs as a restricted database role
Migrations and `setup_database_roles` run as the owner. The running server uses `tcos_app`, which cannot update, delete or truncate the audit log, and cannot change `django_migrations`. This needs one new value in `.env`: `TCOS_APP_DB_PASSWORD`. Docker Compose handles the two connections; `docs/ADMIN_SETUP.md` explains it.

### D-049 What is recorded, and what never is
Recorded: sign-ins (success, failure, blocked), sign-outs, ended sessions, password changes, user creation, edits and (de)activation, role creation, edits and deletion, every permission change (added, removed, scope changed), role assignment and removal, and exports of the audit log. A sanitiser removes anything that looks secret (passwords, tokens, session keys, hashes, one-time codes) at any depth before it is stored. Models can exclude further fields with `AUDIT_EXCLUDE_FIELDS`, which is how child-sensitive fields will be kept out later.

### D-050 Who can see the log, and export
Only the Administrator and the Executive Director can view it (nobody else gets it by default). Nobody can export by default; an administrator must give `audit.EXPORT` to a role on purpose. Exports are CSV, limited to 50,000 rows (narrow the filters otherwise), recorded in the log before the data leaves, and cells that start with a spreadsheet formula character are neutralised. A person limited to "own" scope sees only events they performed; "department" scope sees that department's events.

### D-051 Two honest limits in what is recorded
An idle session that expires on its own is not audited (the server notices only on the next request). A failed sign-in records the username as typed, shortened to 150 characters; a mistyped password in the username box would therefore appear in the log. Both are small and are listed in STATUS.

### D-052 Earlier sign-in history was carried over
Existing login attempts were copied into the audit log once, marked `backfilled`, so the chain does not start empty.

### D-053 Record grants only apply to models with UUID keys
Record grants store a UUID, so a model with another kind of key (the audit table uses a number) cannot be the target of one. The engine skips record grants for such models instead of failing. Found by the first audit API test.

### D-054 New user services wait for their screen
`update_user` and `set_user_status` (with the protections: no self-deactivation, never the last working Administrator, sessions end when someone is deactivated) are built and audited now, with tests. Their screens arrive with user management in Slice 6.

## Slice 4: organisation structure

### D-055 Starting structure (PROPOSAL, please review)
One department for each of the twelve modules, each with a head position, plus an Executive Director position (in Institutional Administration) that the other heads report to: Institutional Administration, Social Welfare, Child Profiles, Education, Medical, Finance, Projects, Human Resources, Procurement, Stores and Inventory, Donor Relations, Reports and Analytics. All are top-level (no nesting) and no people are created. Everything can be renamed, nested or archived from the Organisation screen. The seed only creates what is missing and never undoes later edits. It runs inside a migration, so it is not itself in the audit log.

### D-056 A person's department is their main staff assignment
`user.department` is what department-scoped access reads. It now always follows the person's *main* current assignment, and `update_user` no longer accepts a department. Moving someone changes what they can see at once, in their existing session, with no sign-in needed. A person with no main assignment has no department, so a department-scoped grant gives them nothing until they are assigned. `create_user` still accepts a department for test fixtures; the Slice 6 screen will use assignments.

### D-057 Assignments take effect immediately
An assignment is current while it has no end date. There are no future-dated starts or ends. Transfer ends the old assignment and starts the new one in one step; history is kept. A first assignment becomes the main one. A second main one is refused (use Transfer, or add it as additional). "Make main" demotes the old one to additional. Ending the main assignment leaves the person with no department; nothing is promoted automatically.

### D-058 Who may change the structure
The `administration` module, at institution-wide (ALL) scope only: VIEW to read, CREATE to add, EDIT to change, assign and edit chains, DELETE to archive. By default that means the Administrator can do everything, the Executive Director can do everything except archive, and the Board Member can only look. A department-limited grant is not enough.

### D-059 Archiving rules
Nothing is ever deleted. A department cannot be archived while people work in it, it has active sub-departments, or positions or approval steps in other departments depend on it; a position cannot be archived while someone holds it, others report to it, or a chain names it. The screen explains each reason before the click. Archiving a department also archives its positions and switches off its chains; restoring it brings back only the department, and positions are restored one by one on purpose. Later slices add their own reasons through `ARCHIVE_BLOCKERS` (Slice 5: open requests).

### D-060 No reporting cycles
A department cannot sit under itself, a position cannot report to itself through any chain, and a person's reporting line (a named override or the position's line) cannot lead back to them, including when position lines and overrides combine. Structure changes are serialised with one database lock, and every check reads stored data, not what the caller passed in.

### D-061 Approval chains
A chain belongs to a department and a kind of request (`DEFAULT` applies when there is no more specific one). It has up to 6 ordered steps; each step is a position, a role, a named person, the department head, or the requester's line manager. A chain is replaced as a whole and the before and after are audited. The system works out the real approver when a request is submitted; requesters never choose (rule 11). Nothing uses chains until the Approval Centre (Slice 5), which also enforces that nobody approves their own request.

### D-062 Department heads
A head must hold a position in the department and have an active account. If they leave it, the head post is cleared and the change recorded.

### D-063 Sync policy
Departments, positions and staff assignments are reference data: devices may read them offline later but never change them (structure is online-only, server wins). Approval chains are online-only and are never cached on devices. The organisation API returns names only; no contact details.

### D-064 Staff names are visible to anyone with administration VIEW
Searching for people (to assign or pick an approver) returns names and usernames of active accounts to anyone with `administration.VIEW`, which includes the Board Member by default. Say if that should be narrower (D-034 review).

## Pending owner decisions

Still open in `docs/SCHEMA.md` section 9: approval hierarchy tables (stored in Slice 4, D-061; whether they merge with workflow steps is still open), single versus multi-step approvals, requester-as-only-approver policy, data protection review and hosting region (firm, because the database is in the cloud). Scope semantics are now D-035; default grants are D-034 and need your review.

Also: ratify the TZS tiers (D-020) before Slice 11, and confirm the builder's choices in D-022.

Needed before: Slice 5 (approval chains, requester policy), Slice 11 (TZS ratification), and before deployment (hosting region, data protection review).


---

## Slice 5: Approval Centre (decisions D-065 to D-071)

### D-065 What a "sensitive" role is, and how it is granted (owner principle 3, builds D-044)
A role is **sensitive** if it can reach child, welfare, medical, financial or staff personal data, the audit log, users and roles, or the organisation settings; or if it carries Manage Users, Delete or Export; or if it can approve or reject beyond requests assigned to the holder. The rule is in code (`apps/rbac/constants.py`), not in a setting, so nobody can quietly redefine it, and the roles screen shows why each role is sensitive.
Granting a sensitive role is **only** possible through an approval request (`ROLE_GRANT`). The server refuses the direct route. Rules enforced in `apps/approvals/services.py`:
- the requester must hold Manage Users, and cannot ask for a role for themselves;
- the person receiving the role can never approve it, and neither can the requester;
- the approver is an Executive Director or Board Member; **Administrator, Executive Director and Board Member roles need a Board Member**;
- the approver re-enters their password (high risk, D-H4);
- on approval the role is granted in the same transaction, audited with the request number.
An Administrator can therefore ask for a sensitive role for someone else but cannot make it happen alone.

### D-066 TZS limits are explicit, versioned and approved configuration (owner principle 2, builds D-020)
The limits live in a table (`approvals_tzslimitpolicy`), one version in force at a time, all versions kept. Version 1 is the provisional proposal in D-020 and is shown as **not ratified**. A change is proposed on screen, becomes a `TZS_LIMITS_CHANGE` request, and only takes effect when an Executive Director or Board Member who did not propose it approves it; that approval records who ratified it and when. The risk level of every request is set by the server from the amount and kind; clients cannot set it. HIGH requests need the approver's password again. **Still needed from the owner:** ratify the numbers (a real decision, not a click-through), and say who approves what by amount (SCHEMA 9.7); this slice records risk but does not yet route by amount.

### D-067 Role edits cannot be used to sneak around D-065
A role that has people in it cannot gain sensitive access through the matrix editor. Create a new role with that access; people can then be given it through an approval. Without this, an Administrator could widen a role its holders already have.

### D-068 Multi-step approval, taken from the Slice 4 chains; no approver, no self-approval (closes SCHEMA 9.3, 9.4, 9.6)
Requests follow the department's approval chain for their type, falling back to the department's DEFAULT chain (the Slice 4 tables are used as they are; no second set of workflow tables). The route is frozen when the request is submitted. If nobody other than the requester can approve a step, it **escalates** to the Executive Director, then the Board Member, and the history says so. If still nobody, submission is refused with a plain message; it is never approved by the requester. With no chain at all, the request goes to the Executive Director and says so. Anyone who is an approver must also hold the Approve permission. System request types have a fixed route and never escalate.

### D-069 The approval history cannot be changed, and the database refuses self-approval
`approvals_approvalaction` is append-only in the application, by a trigger (UPDATE, DELETE, TRUNCATE refused for every role) and by the restricted `tcos_app` role (SELECT and INSERT only). A second trigger refuses a review, approval or rejection whose actor is the request's requester. Each step writes the history row, notifications and audit event in one transaction.

### D-070 Data sovereignty: where data lives and who can see it (owner principle 1)
`docs/DATA_SOVEREIGNTY.md` says where each kind of data is stored. The **Access review** screen (Administration, needs Audit View) is built live from the permission tables: for each kind of sensitive data, the people who can reach it and through which role; the sensitive roles and their holders; and what the application cannot protect (database operators, backups). Viewing it is audited. The hosting region is shown as **not decided** until the owner sets `TCOS_HOSTING_REGION`. Notifications are in-app only; no mail is sent because no mail server is configured.

### D-071 One deliberate exception: granting a role from the server console
The first Executive Director or Board Member cannot be approved by people who do not exist yet. `manage.py grant_role_from_console USERNAME ROLE --reason "..."` does it. It needs the server itself, demands a written reason and is audited. Whoever can run it can also read the database, so it belongs to the institution's server operator, not to a day-to-day Administrator.


---

## Slice 6: User management and dashboards (decisions D-072 to D-075)

### D-072 Administrator-set passwords cannot be used to take over a sensitive account (owner principle 3)
An Administrator can create accounts and set a one-time temporary password. The server generates it, shows it once, forces a change at first sign-in, ends the person's sessions and never stores or logs it. It **cannot** be done for yourself, nor for anyone who holds a sensitive role: whoever sees a temporary password could sign in as that person and so get around the second-person approval needed to hold the role (D-065). Those accounts will be reset by a link sent to the person's own e-mail in Slice 7. Until then, a forgotten password on a sensitive account is fixed from the server console by the server operator. Known limit: an Administrator can still lock out or deactivate people (audited), but cannot become them.

### D-073 Accounts are deactivated, never deleted
There is no delete. Deactivating ends sessions at once; the last working Administrator and your own account are protected (D-037). Reactivation is allowed. A sign-in lockout is cleared by an Administrator on the user's page (the earlier "database only" limitation is closed).

### D-074 Dashboard numbers: permission-gated, labelled, never invented (CLAUDE.md rule 8)
Institution-wide figures appear only for people holding the module's View permission at All scope; a department-limited person gets none (the server leaves them out, the screen does not merely hide them). Every figure says what it is: **live** (counted from records), **reference** (the initial figures 85, 42, 43, 15, stored in `core_referencefigure`, shown as "not yet verified"), or **none** ("No data yet"). Children counts stay reference figures until the children module exists (Phase Two). Employees switch to a live count of current staff assignments as soon as one exists, and the earlier reference figure stays visible beside it. Nobody has a screen to mark a figure verified yet; that is a decision for the owner.

### D-075 Department dashboard access
A person may open a department dashboard for their own department, or any department if they hold Administration or Approvals View at All scope, or one inside a department-limited View grant. Anything else looks the same as a missing department (404). Recent activity appears only to people who may view the audit log, within their scope. Printing uses a print stylesheet: menu and controls hidden, tables printed as tables.

## Slice 7: Password reset, two-factor sign-in, document uploads (decisions D-076 to D-084)

### D-076 Password reset by e-mail link only; no password is ever set or seen by an administrator
Reset requests are answered identically whether or not the account exists, and are rate limited per account and per IP address (counted for unknown names too, so the limit cannot be used to find accounts). The link carries a 256-bit random token stored only as a SHA-256 hash, valid for 60 minutes, single use; asking again voids older links. The token is placed in the URL **fragment** (`/reset-password#token=...`), which browsers send neither to the server nor in Referer headers, and the page removes it from the address bar after reading it. A completed reset ends every session of that person and is audited; a refused one is audited too. This **replaces** the Slice 6 temporary-password reset for existing accounts (the endpoint is removed): an administrator can now only press "Send a password reset link", which goes to the e-mail on record. That closes the D-072 gap for sensitive accounts as well. The one-time temporary password given when an account is **created** remains (see D-077).

### D-077 Sensitive access cannot be attached to an account that still has a temporary password; sensitive-role holders cannot have their e-mail changed
Whoever creates an account sees its temporary password once. Until the person has replaced it, that person could be impersonated, so a sensitive role cannot be granted (directly, by approved request or from the console) to an account whose `must_change_password` is still true. Ordinary roles can be granted at once. Because the reset link goes to the e-mail on record, the e-mail of a sensitive-role holder cannot be edited by an administrator (otherwise redirecting it would be a takeover route). Known limit: an administrator can still change the e-mail of ordinary accounts, and sees the one-time temporary password at creation.

### D-078 Two-factor: TOTP (RFC 6238), optional per person, can be required per role
SHA-1, 6 digits, 30-second steps, one step of drift allowed; the secret is shown once as a QR code and as a typed key. It is stored **encrypted** (AES-256-GCM, key from `TCOS_ENCRYPTION_KEY`, each value bound to the user it belongs to so it cannot be copied to another account). Turning it on needs a correct code; recovery codes (10, shown once) are stored only as hashes and each works once. A used code step cannot be replayed. Turning it off, or renewing recovery codes, needs the password **and** a current code. An administrator may mark a role as requiring two-factor (Roles screen); holders must then set it up before the server lets them use anything except their account page (enforced in the API, not just the screen) and cannot switch it off.

### D-079 Two-factor sign-in shares the password lockout and never counts as success early
A correct password with two-factor pending creates only a short-lived (5 minute) "password checked" state in the session, no working session, and is **not** recorded as a successful sign-in (otherwise a guessed password would reset the failure count between code guesses). Wrong codes count as failed attempts toward the same 5-failure lockout; both are audited. Recovery-code use is audited.

### D-080 Lost phone: administrator reset for ordinary accounts, server console for sensitive ones
An administrator holding Manage Users may remove a person's two-factor from their page (audited, with a reason). For anyone holding a sensitive role this is refused, because removing a second factor is a step toward taking over the account; the server operator does it with `python manage.py reset_two_factor <username>`. Known limit: an administrator can still remove two-factor from an ordinary account whose password they do not know, which only returns that account to password-only sign-in.

### D-081 Uploaded files: private store, random names, checks by content, access decided by the record
Files are written under `TCOS_PRIVATE_STORAGE_ROOT` (default outside the code folder; a Docker named volume), mode 600, under a random 32-hex key; the uploaded name is kept only as display text and never used in a path. Allowed types and the size limit are settings (default pdf, png, jpg, jpeg, docx, xlsx, txt; 10 MB). The type must match both the extension and the first bytes (an executable renamed `.pdf` is refused; Office files must be valid archives of sane size); the browser's claimed type is ignored. A SHA-256 is recorded and checked on every download (a changed file is refused and the failure audited). Downloads go only through `/api/v1/documents/<id>/download/`, are always sent as attachments with `nosniff`, `no-store` and a locked-down Content-Security-Policy, and are allowed only to someone who may see the parent record; otherwise the answer is the same 404 as for a file that does not exist. Files are archived, never deleted; the application's database role cannot delete rows from the document table.

### D-082 Attachments on approval requests
The requester may attach files (up to 10) while the request is a draft or open, and may remove them only while it is still a draft: once submitted, the files are part of what approvers saw. Anyone who can see the request can list and download its files. Default classification is CONFIDENTIAL; CHILD_SENSITIVE is not allowed on approval requests. Other modules register their own rules when they exist (Phase Two).

### D-083 Virus scanning is a hook, not a scanner
No scanner ships with this release. Every file is recorded `NOT_SCANNED` and the screen says so, unless `TCOS_CLAMAV_HOST` points to a ClamAV daemon, in which case an infected file is refused. `TCOS_REQUIRE_VIRUS_SCAN=true` refuses all uploads when scanning is not available. The ClamAV client follows the clamd protocol but **has not been run against a real ClamAV**.

### D-084 Document uploads are online-only; nothing is queued offline
Consistent with D-H1 and CLAUDE.md rule 13: no file content is held in browser storage, and the upload screen reports a connection failure instead of queueing. Offline attachment is a later decision.


## Owner's proposed Board decisions, 26 November 2026 (D-085 to D-087)

Source: the owner's "TCOS Board Decisions, Proposed Draft" PDF and two follow-up messages. **None of this is formally ratified by the Board.** Status words used below: **Direction** (build to it now), **Provisional** (built or recorded, still needs Board ratification), **Outstanding** (not decided or not built).

### D-085 Answers to the 21 Board items (proposed, not ratified)

| # | Subject | Proposed answer | Status |
|---|---|---|---|
| 1 | Who manages devices | Administrator registers; Administrator or Executive Director revokes; a user may suspend their own device; reactivation only by an Administrator after a recorded identity check | Direction (built in Slice 8) |
| 2 | Changes from a revoked device | Quarantined; an independent reviewer decides | Direction (Slice 8 holds and reviews them; applying accepted changes arrives with sync in Slice 9) |
| 3 | Inactivity lock | 5 minutes | Direction (value exposed in Slice 8; the lock screen arrives with the offline store in Slice 9) |
| 4 | iPhone tester | One named tester appointed by the Executive Director. The owner has said the founder or the auditor | Outstanding: the name is not recorded here (no personal names in the repository) |
| 5 | TZS risk limits | Low up to 200,000; Medium 200,001 to 2,000,000; High above 2,000,000; always-High kinds; review after 90 days | **Provisional, not ratified** (D-020, D-066 unchanged) |
| 6 | Approval by amount | Up to 200k Department Head; 200,001 to 2m Department Head and Finance Approver; 2m to 10m Executive Director and Finance Approver; above 10m the Board | Provisional; routing by amount is built in Slice 11 after ratification |
| 7 | Hosting region | Tanzania preferred | Outstanding |
| 8 | Data-protection review | A qualified review before any children's data is stored | Production condition |
| 9 | E-mail | Organisation-controlled domain, Executive Director owner, designated IT administrator | Outstanding |
| 10 | Backups | Named backup owner; daily encrypted backups of database and files; weekly off-site copy; monthly restore test; 2FA key stored separately | Production condition (scripts in Slice 12) |
| 11 | Temporary passwords | Replace with e-mail invitations | Outstanding (needs e-mail) |
| 12 | Mandatory 2FA | See D-086 | Direction |
| 13 | 2FA reset for sensitive roles | See D-086 | Direction |
| 14 | Files | 10 MB and the listed types; malware scanning; encryption at rest; retention schedule | See D-086; Slice 12 and a production blocker |
| 15 | Password reset | 60 minutes, single use, 3 per hour | Accepted as built |
| 16 | Permission matrix | Approve the principles only; **do not ratify the D-034 matrix** | D-034 remains under review with the real role owners |
| 17 | People search | See D-086 | Direction |
| 18 | Departments | Do not create one department per module; the Executive Director confirms the real structure | Outstanding (D-055 structure unratified) |
| 19 | Verifying reference figures | Executive Director plus an independent reviewer | Direction (not yet built) |
| 20 | Clinical and welfare access | Module-specific access for Medical, Social Welfare and Education Officers where needed | Direction |
| 21 | Acceptance | A user-acceptance checklist before production | Outstanding |

### D-086 Owner's answers to the follow-up questions (proposed, not ratified)

- **Mandatory 2FA (#12).** Required for: Administrator, Executive Director, Board Members, Finance Officer and Finance Approver, HR Officer, Medical Officer, Social Welfare Officer, Education Officer, Department Heads, and any user with access to children's records, staff records, financial information or security administration. Storekeeper and Procurement Officer may be exempt only while their permissions stay limited to routine inventory and procurement work, with no sensitive financial information, staff records or privileged approvals; if their permissions grow, 2FA becomes mandatory. The rule must be **permission-based as well as role-based**, so a new role cannot bypass it. *Not yet built:* today 2FA is a per-role switch (Slice 7). The permission-based rule is outstanding work.
- **Financial approval (#6).** The **Finance Approver** is a separate designated responsibility, not automatically the Finance Officer role; the Head of Finance normally holds it, with formal delegates. A Finance Officer may prepare and process but never approve their own transactions. **Payroll** and **staff loans and advances** are always High risk and follow dedicated routes (Payroll: prepared and checked by Finance and HR, approved by the Executive Director and an independent Finance Approver. Loans: reviewed by HR and Finance, approved by the Executive Director and an independent Finance Approver). Anyone with a personal interest must declare it and take no part. **Above TZS 10 million** needs a formal Board majority decision at a properly constituted meeting, recorded in TCOS; the Chair alone cannot approve. Provisional until ratified. *Not yet built.*
- **Board representative for 2FA resets (#13).** Default: the Board Chair. If the Chair is unavailable or affected, the Board formally appoints an alternate. Recognised through a **dedicated, restricted designation in RBAC, with effective dates and audit logging**. The Executive Director cannot appoint themselves or change the designation. An Executive Director's own 2FA reset needs the designated Board representative. Identity verification is always required. *Not yet built.*
- **Board directory (#17).** Board Members see name, position and department only; no usernames, e-mail addresses or phone numbers through general people search. Administrators and the Executive Director keep full search; Department Heads stay inside their department. *Not yet built.*
- **File retention (#14).** No single period. Separate schedules at least for: children's personal and safeguarding records; medical records; employee and HR records; financial and accounting records; procurement and inventory documents; general operational documents; audit and security records. The Executive Director coordinates the schedule with department heads, subject to legal and data-protection review. **No automatic deletion** until periods are approved. Support legal holds, documented deletion and secure disposal. *Not yet built.*
- **Slice 12 security work.** Malware scanning, encryption at rest and backup and restore scripts are developed in Slice 12 and are **production blockers for sensitive information**: they must be completed and tested first.
- **Slice 8** is approved to proceed.

### D-087 Additional safeguards requested by the owner (to be designed; none built)

1. **Dual authorisation.** Sensitive role assignments and financial approvals need independent approval. (Role grants already go through the Approval Centre, D-066; financial routing is Slice 11.)
2. **Emergency access.** A controlled "break-glass" procedure with automatic alerts and retrospective review. Not designed yet.
3. **Child safeguarding.** Access to children's records is purpose-limited and auditable. Must be in place before the children module (Phase Two).
4. **Business continuity.** A tested recovery process for failure of the hosting provider, database or internet connection. Slice 12 together with backups.
5. **Governance oversight.** Periodic Board reports on access changes, security incidents, financial approvals and safeguarding-related activity. Not designed yet; the audit log already holds the raw material.

**Implementation order proposed:** Slice 8 devices (now); then the small governance changes (people-search narrowing, two-person verification of reference figures, the Board-representative designation and the 2FA-reset request, permission-based 2FA); then Slices 9 to 12 as planned, with safeguards 2 to 5 designed before Slice 12.

### D-088 Owner's answers of 27 November 2026 (proposed, not ratified)

- **iPhone tester (D-085 #4).** The founder or the auditor. No named person yet: the Executive Director still has to name one individual before Slice 10 is tested on a real iPhone. Until then iPhone behaviour is **unverified**.
- **Slice 12 security work.** Accepted as proposed: malware scanning, file encryption at rest and backup/restore scripts are built in Slice 12 and are **production blockers** for sensitive data.
- **Safeguards 1 to 5 (D-087)** are kept as listed; none is built yet. Dual authorisation already covers sensitive role grants (D-066); the rest is designed before Slice 12.

## Slice 8: Device registry, enrolment and revocation (decisions D-089 to D-094)

### D-089 Proof of possession: a signed server challenge (mechanism)

- At enrolment the browser makes an **ECDSA P-256** key pair with Web Crypto, **non-extractable** (the private key can sign but can never be read out, even by the page). Only the public key (base64 SPKI) is sent. Signatures are Web Crypto raw `r||s` (64 bytes), SHA-256.
- Enrolment: the person signs in, enters the one-time code, and signs `tcos-device-enrol:<code>`. The server checks the signature with the public key it was just given, so the code and the key are bound.
- Later (link a session, check in, send held changes): the device asks for a **challenge** (random 192-bit nonce, 120-second life, single use, consumed even when the signature is bad) and signs `tcos-device-proof:<device id>:<nonce>`. A stolen password or session cannot do this. Challenges are handed out for unknown device ids too (no way to learn which ids exist) and are throttled (10 per device per minute).
- Checked against a **real Chrome** (Web Crypto output accepted by the server's verifier; tampered message refused; private key not exportable).
- **Not covered:** an attacker who controls the device while it is unlocked can still use the key. The key stops copying, not misuse in place.

### D-090 Device life cycle

States: waiting to be enrolled, active, **suspended**, revoked, lease expired. (`SUSPENDED` is added to the SCHEMA states by D-085 #1.)

- Administrator registers a device and receives a **one-time enrolment code** (12 characters without look-alike letters, shown once, stored only as a SHA-256 hash, valid 24 hours, a new code retires older ones). Every wrong, used or expired code gives the same answer and is audited.
- **Revoke** (Administrator or Executive Director; reason required): ends every session of the device at once, queues a wipe instruction, final. A revoked device is registered again from scratch.
- **Suspend**: a person suspends their own device (lost phone); the Administrator or Executive Director can also revoke. Reactivation of a suspended or expired device is **Administrator only**, needs a **recorded identity check** (note of at least 10 characters), and an Administrator **cannot reactivate their own device**.
- **Lease** (default 7 days, `TCOS_DEVICE_LEASE_DAYS`): each check-in renews it. An expired device is marked expired, told to wipe, and must be reactivated. An Administrator may extend a lease by 1 to 30 days. Revoked devices never get their lease renewed.
- **Deactivating a user revokes all their devices.** Password reset and every "end sessions" path already end sessions, device sessions included.
- Inactivity lock time is 5 minutes (`TCOS_INACTIVITY_LOCK_SECONDS`, D-085 #3). The setting is reported to the client; the lock screen itself belongs to Slice 10.

### D-091 Permissions for devices

New modules `devices` and `sync_review` (both **sensitive**, so granting them to a role goes through the Approval Centre). Defaults: **Administrator** devices VIEW, CREATE, EDIT, APPROVE; **Executive Director** devices VIEW, EDIT (can revoke, cannot register or reactivate); both roles `sync_review` VIEW and APPROVE. Existing installs get these grants by migration `rbac 0004`; it only adds, never changes or removes. These grants join the unratified D-034 matrix (flagged for the role owners). `APPROVE` on `devices` and `sync_review` is scope ALL because these decisions are not routed through an approval chain; independence is enforced by D-093.

### D-092 Sessions, offline permission and logout

- `user_session.device_id` ties a login session to a **proven** device. Enrolment links the enrolling session; later sign-ins link through the challenge. Revocation or suspension ends those sessions immediately.
- `/auth/me/` returns `device {registered, device_id, offline_allowed, lock_after_seconds}`. **Offline is allowed only on a registered, active device whose key was proven for this session.** Any other browser can sign in online but is never offline-enabled.
- Logout now answers **200** with `{clear_local_data, clear_key_material}` instead of 204: unregistered browsers are told to clear local data; registered devices may keep their (future) encrypted store but always drop unlocked key material.
- If a person suspends or revokes the very device they are using, the browser session is cleared cleanly.

### D-093 Changes from a blocked device are held, and an independent person decides

A revoked, suspended or expired device may send its changes to one endpoint that **stores and never applies** them (proof of the device key required; resending is idempotent by mutation id; 64 KB per change, 100 per batch). A reviewer with `sync_review` APPROVE accepts or discards with a written reason. **Not independent, and refused:** the device's own user, the person who registered it, and the person who revoked or suspended it. **Accepting only records the decision.** Applying an accepted change to a record needs the sync engine and arrives in Slice 9. The same table feeds the SCHEMA's `sync_mutation` QUARANTINED status then.

### D-094 Web Crypto needs a secure context; the key store

`crypto.subtle` exists only on HTTPS or `localhost`. Production must therefore be served over HTTPS (already required). The key is kept as a non-extractable `CryptoKey` in IndexedDB; this holds no institutional data. Rule 13 (nothing sensitive in unprotected browser storage) is respected because a non-extractable key cannot be read; the encrypted data store is Slice 10. A wipe instruction deletes the key from the browser.

### D-095 People search has three tiers

Administrator and Executive Director (users VIEW, scope ALL) get the full search by name and username. A **Board Member** (no `users.VIEW`) gets a restricted directory: name, position and department only, searched on those three fields, and usernames are stripped from every organisation response for such a viewer. **Department Heads** stay within their authorised scope. Open: the HR Officer still holds `users VIEW ALL` (full list); not changed without the owner's decision.

### D-096 Two-factor is required by permission, not only by role

`twofactor.required_reasons(user)` is the single rule. 2FA is mandatory if any of these holds: the account flag; a role flagged "requires two-factor"; **the combined live permissions of all the person's roles are sensitive** (`sensitivity_of`: administration, children, social welfare, medical, finance, HR, users, audit, devices, sync review, education, plus manage-users, delete and export, plus decision rights beyond assigned/own scope); head of a department; designated Board representative. A **new role therefore cannot bypass it**: it is judged by what it can do. Switch `TCOS_PERMISSION_2FA` is True in base settings and **off only in the test settings** so older role tests stay readable; a test fails if dev or prod turn it off. Donors are not in the list (open question). A person who is required but has no 2FA set up is blocked from everything except 2FA set-up.

### D-097 Reference figures need two separate verifications

A figure becomes `is_verified` only when **both** an Executive Director and an independent reviewer have verified it. Each gives written evidence (15+ characters) and re-enters their password. The reviewer is a Board Member who is not the ED and did not last change the number; one person cannot give both. Both names, evidences and the verification date are stored (`ReferenceFigureVerification`) and audited. Changing the number voids existing verifications. Reviewer role is one constant (`REVIEWER_ROLE`); an external auditor role can replace it if the owner wants. Figures 85/42/43/15 remain **unverified** until this is done by real people.

### D-098 Designated Board representative

`BoardRepresentative` (primary or alternate; effective from/to; reason; request number; approver; end details). Appointed or ended **only through the Approval Centre**: requested by an Administrator or a Board Member, approved by a different Board Member; the Executive Director cannot request, approve or end it; nobody nominates themselves; the designee must be an active Board Member. Dates are checked at decision time. Audited (`BOARD_REP_DESIGNATED`, `BOARD_REP_ENDED`).

### D-099 Two-factor reset goes through approval

For anyone whose 2FA is required, the direct administrator reset is refused. An administrator (users MANAGE_USERS) files a request with an identity check and reason; the **Executive Director** approves; for the **ED's own reset** the approver is the **designated Board representative**, and the ED can never approve their own. On approval the 2FA record and recovery codes are removed and all the person's sessions end (`TWO_FACTOR_RESET_APPROVED`). The server console command `reset_two_factor` remains as documented break-glass. Direct reset still exists for accounts that do not require 2FA.

### D-100 Owner instructions of 27 and 28 Nov 2026

1. **iPhone tester (Slice 10): outstanding.** The ED must formally appoint one named internal staff member; the founder or auditor only if the ED chooses them. Not assumed. Awaiting the full name.
2. **Order:** governance first (this delivery), reviewed, **then Slice 9**. Slice 9 has not been started.
3. **Slice 12 production blockers stay mandatory**: malware scanning, encryption at rest, backup and restore testing.
4. Approval to develop is **not** approval to put real sensitive data into production.

### D-101 Slice 9: how synchronisation decides what a device gets

Pull is worked out from three things: the change log (what changed after the device's cursor), the person's permissions **now**, and a per-device ledger of what was sent. A record that comes into scope sends itself; one that leaves scope is sent as a purge instruction; an archived one as a tombstone; first sync or an unreadable cursor gives a full snapshot. The cursor is `<change number>.<pull number>`: the ledger only counts a record as held after the device's next request proves it received the earlier answer, so a lost response is simply sent again and nothing is skipped. Change-log appends take a transaction-level advisory lock (after the audit chain lock, always in that order) so sequence order is commit order.

### D-102 The change log is written by model signals, not by each service function

SCHEMA 8A said service functions append to the log. Signals on the registered models do the same inside the same transaction and cannot be forgotten by a new code path; the one bulk insert (notifications) appends explicitly. The log holds no record content: only type, id, version, field names, source device and who. Marking notifications read is now a service (`mark_read`) so each read is versioned and logged. Requests of system types (2FA reset, Board representative, role grants and so on) are never logged or synced, because their payloads hold sensitive detail.

### D-103 What a device may do (policy registry)

Read: departments, positions, staff assignments (names, position, department only), general approval requests, own notifications. Write: create, edit a draft and **submit** general requests (server resolves the approver; created_offline, origin device and all numbers are server-set), and mark own notifications read. Everything else a device sends is refused (read only) or answered REQUIRES_ONLINE (approve, reject, review, cancel). A change from a device that is blocked or whose lease expired is stored as QUARANTINED and never applied. Conflicts: a stale `base_version` applies nothing and opens a conflict holding the server snapshot and the proposed change; field-level merge only where a policy allows and the changed fields do not overlap. Resolution (keep server, apply mine, edit) is a new mutation, judged like any other.

### D-104 Slice 9 limits, stated honestly

- Accepted quarantined changes are **still recorded, not applied** (D-093). Applying a change made by a now-blocked device is a decision the owner should make (re-check of permissions, who signs). Not built.
- The Slice 8 `QuarantinedChange` table remains the reviewers' store; the same change also gets a QUARANTINED mutation row. Folding them into one is deferred.
- The change log is not seeded for records that existed before Slice 9; the ledger finds them at first pull.
- Rate limit is counted from the history table (60 requests a minute per device by default); payload limit 256 KB and 50 changes per push.


### D-105 Slice 10: the offline client's local encryption

- **Key design.** A random data key (AES-256-GCM) encrypts every local record, queued change and cached profile. The data key is stored only **wrapped** (encrypted) by a key derived from the person's password. After unlocking, the data key is held in memory as a **non-extractable** Web Crypto key. Locking, sign-out and a page reload drop it. Each record is sealed with the user id, record type and record id as authenticated data, so a record copied into another slot fails to open.
- **PBKDF2-HMAC-SHA-256, 600,000 iterations, not Argon2id.** Argon2id is stronger against graphics-card guessing, but the browser has no built-in Argon2; it would need a WebAssembly library as a new dependency that has to be vetted and updated. PBKDF2 is built into every browser, has no dependency, and the iteration count is stored with the key so it can be raised later (the key is re-wrapped at the next sign-in). Revisit if the owner wants Argon2id. Weak passwords stay the main risk; the server's password rules apply to the same password.
- **Password change** re-wraps the same data key under the new password, so local data survives. If the stored key cannot be opened after an online sign-in (password changed elsewhere), the old local data is **erased** and a fresh vault is made, and the person is warned. Unsynced changes in that case are lost; this is stated on screen.
- **Wrong-password handling:** none for the first two; then 1 s, 2 s, 4 s ... up to 60 s; the local data is erased after 10 wrong passwords in a row (set in code, not by the person). Inactivity lock follows the server setting but never below 30 seconds.
- **Offline start.** The app opens offline only on a registered device with a vault: the page shell comes from the service worker, then the password unlocks an encrypted copy of the person's profile and permissions. No password, no data. Nothing sensitive is in localStorage, sessionStorage, cookies or the cache.
- **Edits to an unsent request are folded into its queued create**, so the server sees one change, not a chain. A submit stays a separate change so the approval history shows it.
- **Honest limits.** These rules run in the browser. A tampered browser can ignore the lock, the lease and the wipe; the server remains the authority and refuses blocked devices, but data already on a stolen unlocked device is only as safe as the password. iPhone Safari may evict site data for sites not used for a while and has no background sync; changes are sent when the app is opened. Neither was tested on a real iPhone (the iPhone tester is still to be appointed).

### D-106 Slice 11: risk levels stay provisional until ratified, and then any amount is HIGH

The owner has not supplied real TZS thresholds. Until a Board Member or the Executive Director (not the proposer) ratifies a set of limits, the server treats **any request with an amount as HIGH** and the limits screen says so. A request with no amount and not in an always-high kind is LOW. The provisional 200,000 and 2,000,000 tiers are kept as the starting proposal only; they take effect when ratified (D-020, D-066). The risk level is set by the server at submission; a device that sends one is told it must be done online and nothing is stored.

### D-107 Slice 11: fresh online re-authentication for HIGH-risk decisions

A HIGH-risk approve or reject needs one of: the approver's password with the decision, a current authenticator code with the decision, or a confirmation made through `POST /api/v1/auth/reauth/` within the last `TCOS_REAUTH_MINUTES` (default 5). The time is kept in the server-side session, so it cannot be claimed by a client and ends with the session. A confirmation by one person never helps another. Failed and successful confirmations are audited (`REAUTH_FAILED`, `REAUTH_CONFIRMED`). Recovery codes are not accepted for this. All of it needs a live connection; nothing about it can be queued.

### D-108 Slice 11: what a device can never send

Any push that carries an approver, a decision, a status other than SUBMITTED, a step, a risk level, a request number, a requester or department, or that targets a decision record (`ApprovalAction`, `ApprovalAssignee`, `TzsLimitPolicy`), or that tries to cancel, is answered REQUIRES_ONLINE and **nothing is stored or changed**. This is the same answer in every case, so the device shows one plain message. Submitting still works: the server runs the normal submit, picks the approvers from the organisation **as it is when the change arrives**, writes "submitted from a device after working offline" into the request history, and tells the approvers the request arrived from an offline device. Separation of duties is unchanged: the requester can never review, approve or reject, however it was raised.

### D-109 Slice 11: the reusable pending-only policy for financial records

`apps/sync/pending_only.py` gives every Phase Two financial record the same offline rules: it is created as `PENDING_APPROVAL` with `created_offline` and the origin device set by the server; a device cannot send a status, approver, approval time, number, balance or posted flag; edits from a device are allowed only while pending and only by the person who raised it; the only way to become `APPROVED` is `approve_record`, an online function that refuses the person who raised the record. The database also refuses an approved record with no approver or approved by its own creator. It is proved with a test-only model (`LedgerEntry` in `tests/rbac_testapp`), which is not in the product.

### D-110 Slice 11: accepting a held change applies it, or it stays held (replaces the limit in D-104)

An independent reviewer's "Accept" now applies the change **through exactly the same checks as a push**, as the device's own user: that person's permissions now, the record's version, the policy for the record type, decisions refused, approvers chosen by the server. If any check fails (the person is inactive, the record moved on, it is a decision, the earlier change it depends on has not been accepted), nothing is applied, the change stays held, the reviewer is told why in plain words and the attempt is audited (`QUARANTINE_APPLY_REFUSED`). A successful accept is audited (`QUARANTINE_APPLIED`) and its sync history row is updated. Held changes are reviewed in order (a create before the submit that depends on it). The reviewer must still not be the device's user nor the person who registered, suspended or revoked it. **Owner question:** is it acceptable that accepting a held change applies it as the original person, with the reviewer recorded as the one who allowed it? The alternative is to require the person to re-enter it online.

### D-111 Slice 12: uploaded files are encrypted by the application, at rest

Each stored file is sealed with AES-256-GCM in 64 KiB chunks. The key is derived (HKDF) from `TCOS_ENCRYPTION_KEY`; each chunk is bound to the file's storage key, its position and a "final" marker, so a chunk cannot be moved, reordered or cut off without detection. The checksum on the document record is of the plain content, so download still proves integrity; a damaged file is reported and audited, never served. Older plain files are converted by `encrypt_stored_files`. **Not covered:** the database itself and the running server's memory; that needs disk encryption (ADMIN_SETUP section 19).

### D-112 Slice 12: production requires a virus scanner

In production the server refuses to start without `TCOS_CLAMAV_HOST`, and uploads are refused when the scanner cannot be reached. Running unscanned needs the explicit setting `TCOS_REQUIRE_VIRUS_SCAN=false`, which is recorded as an owner-accepted risk. The scanner client was tested against a real clamd, with locally defined test signatures (not the full public signature set).

### D-113 Slice 12: backups are encrypted to a public key the server cannot reverse

`scripts/backup.sh` encrypts with `age` to a public recipient; the private key is held by the institution. A stolen server therefore cannot read old backups. Restores go only into an empty database, and afterwards every device is forced to take a fresh full copy (`sync_after_restore`), so data lost since the last backup cannot linger on devices as if current. Data accepted after the last backup is lost; that is a stated limit.

### D-114 Slice 12: a failed local save never leaves a queued change behind

Found by the storage-full test: the offline client queued a change first and saved the local copy second, so a full device could keep a queued change with no local record. Creation now removes the queued change if the local save fails, and browser storage errors (quota) are reported as "not enough space on this device".

### D-115 Slice 12: `cryptography` upgraded to 50.0.2

`pip-audit` reported known vulnerabilities in 46.0.3 (the library that encrypts files and two-factor secrets). Pinned to 50.0.2; `pip-audit` and `npm audit` are clean at the time of writing and must be re-run before go-live.

## Owner decisions received after Slice 12 (2026-12-01)

The owner gave these as implementation directions. They are **not** Board ratification of financial thresholds and **not** production approval. Status of each against the code is in `docs/STATUS.md` ("Owner decisions: implementation status").

- **D-116 (D-110 resolved).** Applying an accepted held change keeps the original user's identity. The audit trail must show three separate facts: the original author (the device's user), the independent reviewer who authorised it, and the system process that applied it; plus approval time, original device, change details and outcome. The reviewer must never appear as the author and may not review their own changes. Sensitive or high-risk changes need the additional approval or online re-entry their workflow requires.
- **D-117 (TZS thresholds).** No numbers are invented or activated. Until the Board ratifies figures, any request or transaction with an amount is high risk. A proposed schedule is to be prepared for Board review from real transaction patterns, budgets and exposure; the final figures are recorded as a formal Board decision before activation.
- **D-118 (password hashing).** Argon2id on the server, using the maintained backend implementation; no browser WebAssembly dependency for password hashing. Existing hashes migrate on next login; no forced resets. Client-side key derivation (offline vault, D-105) stays PBKDF2 and is documented separately with its trade-offs.
- **D-119 (audit).** Critical events are written by explicit service-layer functions inside the same transaction as the operation (financial transactions and approvals, user/role/permission changes, sensitive record access and changes, 2FA resets and security changes, held-change approvals). Model signals may only supplement. Bulk and other paths that bypass signals must be covered.
- **D-120 (independent reviewer).** May be a formally appointed independent auditor, not only a Board Member; may not review figures they prepared; the Board appoints and replaces them. The Executive Director's own 2FA reset goes to the separately designated Board representative, not the auditor by default.
- **D-121 (HR Officer).** HR sees the employee directory and relevant employment records, not the full system user list, privileged account information, security settings or role management. Sensitive HR fields are permission-controlled.
- **D-122 (donor two-factor).** Mandatory 2FA is decided by permission, not role name: required for any account that can reach sensitive financial information, administrative functions or privileged organisational data; not for donors who see only their own donor information and giving history.
- **D-123 (iPhone tester).** Still outstanding. The Executive Director must name one internal staff member with an iPhone. The auditor is not the operational tester. The Slice 10 iPhone acceptance test stays **pending**.

### D-124 Slice 12b: how the owner's directions were built

* **Independent Auditor role** (`INDEPENDENT_AUDITOR`): `audit` VIEW, `sync_review` VIEW/APPROVE, `reports` VIEW, plus the ordinary "own requests" and "assigned approvals" cells so they can give a figure verification. Sensitive, so it requires two-factor by the existing permission rule. Installed databases get the role from migration `rbac.0005` (or `seed_rbac`).
* **Figure reviewer** may hold `BOARD_MEMBER` or `INDEPENDENT_AUDITOR`, not `EXECUTIVE_DIRECTOR`, and never the person who last changed the number.
* **HR**: the seeded HR Officer loses `users` VIEW. This is a deliberate narrowing the owner asked for; migration `rbac.0005` removes only that grant, only from the system-seeded role, and its reverse puts it back. Other edits an administrator made to roles are untouched.
* **Held changes**: three identities are kept apart in the audit metadata (`original_author`, `approved_by`, `applied_by`); the applied record belongs to the original author.
* **Not built, by decision of scope**: second approver for high-risk held changes; audit-coverage test (D-119); the Finance band proposal (needs real data).

### D-125 Backup destination and key custody (owner direction, 2026-12-03)

Off-site destination: an encrypted store in Tanzania if a provider passes due diligence; otherwise a reputable regional provider with documented transfer safeguards and a contract. Requirements: encrypted before leaving the server; a **separate backup account and credentials** (never the production database login); encryption keys kept apart from backup files and from the hosting account; MFA and access logging on; restore tested regularly and the result recorded; one recovery copy that an ordinary application administrator cannot alter or delete (object-lock/write-once or a copy under a different account). Custodian 1: Executive Director (primary key custodian). Custodian 2: Board Treasurer or a formally appointed Board representative (independent recovery custodian). Neither may be the only person able to recover the system. Keys are never e-mailed, never in `.env`, never stored with backups; access to the recovery key needs **two people authorising together**. The people's names are to be supplied by the Executive Director and the Board; none are recorded here.

## Phase Two, Slice 13: Child profiles and social welfare (decisions D-126 to D-129)

Owner direction (2026-12-20): "use your recommendations".

### D-126 Child records are online only; three field tiers
* Child data is `CHILD_SENSITIVE`: no offline copy, nothing in browser storage, no service-worker caching (D-H1 confirmed). The `children` app declares `CHILD_SENSITIVE_POLICY`.
* **BASIC** (`children` VIEW): name, date of birth, sex, admission number, status. **WELFARE** (`social_welfare` VIEW): background, guardians, placements, standard case notes, care plans and reviews, documents. **RESTRICTED** (`safeguarding` VIEW, held by the Safeguarding Lead, or a per-child grant named by the lead): restricted notes and concerns. A reporter sees only the concerns they raised.
* The Executive Director gets welfare but not safeguarding by default. Medical and Education see basic details only.
* New role **Safeguarding Lead** (owner of the restricted register). **The person appointed is not yet named**; the owner must supply it.

### D-127 Viewing is audited; no names or note text in audit, logs or titles
Opening a record writes `CHILD_VIEWED` (restricted material: `CHILD_RESTRICTED_VIEWED`). Audit metadata and approval titles carry the admission number and ids only. Case notes, concern updates and care-plan reviews are append-only at database level; corrections are new notes pointing at the original.

### D-128 Admission and exit go through the Approval Centre
Two system request types, `CHILD_ADMISSION` and `CHILD_EXIT`, routed to the Executive Director, HIGH risk (re-authentication, online only). The requester can never decide their own request. Rejection or cancellation releases the child to the previous status.

### D-129 Real children's data waits
Slice 13 is tested with fictional children only. Real records wait for the child-protection and data-protection review (including Tanzanian law), an HTTPS production image and off-site backups (D-125).

### D-130 Safeguarding Lead appointee (owner, 2026-12-20)
The Safeguarding Lead is **the manager** of the Home (the post, not a named person). An Administrator assigns the `SAFEGUARDING_LEAD` role to whoever holds that post; the role is sensitive, so granting it goes through the Approval Centre. No personal name is recorded here.

## Slice 14: Medical (decisions D-131 to D-134)

Owner direction (2026-12-20): go ahead with Slice 14. The scope below is the developer's proposal, built on the Slice 13 rules; the owner may change it.

### D-131 Medical records have their own key
The `medical` module is the only key to a child's medical record. Welfare staff, the Executive Director (consistent with the role description "except individual medical records"), the Safeguarding Lead, Education, the Administrator and HR do not see it. Without access the API answers 404. Opening a record writes `MEDICAL_VIEWED`; audit metadata carries the admission number and ids only, never diagnoses or medicine names. Medical data is `CHILD_SENSITIVE`: online only, never on a device (D-H1). The Medical Officer reads children's basic details only (as in Slice 13), not welfare records.

### D-132 What is recorded
Health summary (blood group, allergies, long-term conditions, disabilities, notes; versioned), visits/consultations, immunisations, growth measurements, medicine courses, and medical documents (parent type `child_medical`, encrypted and virus-scanned). Visits, immunisations and measurements are append-only at database level; a mistake is fixed by a new entry that points at the old one. Medicine courses may be stopped once, with a reason, and are never deleted. A "needs attention" list shows follow-ups, vaccine doses and ending medicine courses for the next 30 days.

### D-133 No dedicated field for HIV status or similar
Deliberately not built. Such information is sensitive enough that the owner should decide, with a clinician and the data-protection review, whether and how it is recorded and who may see it. Until then clinicians should not enter it in free text.

### D-134 Not built (open)
Dispensing and stock of medicines (belongs with Stores), growth charts against WHO standards, appointment booking, and hospital referral letters as structured records.

### D-135 Medical access policy (owner, 2026-12-20)
Owner agreed: the Executive Director has no automatic access to individual medical records; organisational oversight does not mean unrestricted access to personal medical information. Policy: Executive Director none; Administrator none; Medical Officer access across departments when needed for medical duties; Department Heads only relevant information where explicitly authorised; other staff none unless specifically authorised. **As built (Slice 14):** the only key is the `medical` permission, held by the Medical Officer role. "Explicitly authorised" is currently done by an Administrator giving someone a role that holds `medical` through the Approval Centre (sensitive role). A per-child, per-person medical grant like the safeguarding one is **not built**; the owner should say whether Department Heads need it.

## Slice 15: Education (decisions D-136 to D-138)

### D-136 Education records
Child-linked education data is `CHILD_SENSITIVE`: online only, never on a device. The Education Officer reads and writes. The Executive Director may **read** (existing role grant `education VIEW`; education progress is organisational oversight, unlike medical, see D-135) but not write. Welfare, Medical, Safeguarding Lead, Administrator, HR and Finance have no access. Without access the API answers 404. Opening a record writes `EDUCATION_VIEWED`; audit metadata carries the admission number and ids only, never scores, subjects or remarks. Report cards and certificates attach as parent type `child_education` (encrypted, virus-scanned, education key).

### D-137 What is recorded
Schools (reference list, not child data), education summary (previous schooling, learning needs, support plan, hopes; versioned), enrolments (one active school per child; ended as completed, transferred or withdrawn, never deleted; only children in care), term results per subject (score 0 to 100), and term attendance (days open and present). Results and attendance are append-only at database level; a mistake is fixed by a new entry that points at the old one, and the newest attendance entry for a term is the one shown. A "needs attention" list shows children in care aged 4 to 18 with no school, and children whose latest term attendance is under 80% (a prompt to look, not a judgement).

### D-138 Not built (open)
School fees and requirements (belongs with Finance), timetables, national exam registration, and grade scales or class rankings (the Home has not told us its grading scheme; scores and a free-text grade are stored). Welfare staff cannot see education progress; if the owner wants social workers to read it, that is a one-line role change.

## Owner decisions, 20 December 2026 (D-139 to D-140), applied to Slice 15

### D-139 Welfare staff read education progress
The seeded Social Welfare Officer role gets `education` VIEW (read-only). Installed databases get it from migration `rbac.0007`; reverse removes only that grant. Welfare staff still cannot add or change education records.

### D-140 Configurable grading, with history kept
* **Grade scale** (`GradeScale`, `GradeBand`): the Home defines its own grades. Each grade starts at a percentage and lasts to the next grade's start; the lowest must start at 0%, so there are no gaps or overlaps. Nothing about the scale is hard-coded: no assumed A to F.
* **A scale is never edited.** Changing it creates a new version (with a reason) that becomes the active one; older versions stay readable. The database refuses to change or delete grade bands or scales.
* **Each result stores** the assessment type, subject, score, maximum score (default 100, so 15/20 works), the grade, and the scale version that produced the grade. The server works out the grade from the percentage and the active scale; a client cannot supply a grade. So changing the scale later never rewrites an earlier result.
* **Assessment types** (Examination, Test, Assignment to start) are a configurable list.
* Teacher remarks stay optional. Academic period is year and term 1 to 3.
* **Open:** a scale change takes effect on the Education Officer's EDIT right alone; the owner may want it to need Executive Director approval. If no scale is set, results are stored with a score only and no grade.

## Slice 16: Finance (decisions D-141 to D-146)

Owner direction (2026-12-20): go ahead with Slice 16. The design below is the developer's proposal.

### D-141 The ledger is append-only; mistakes are reversed, never edited
Amounts are whole Tanzanian shillings (integers). Ledger entries cannot be changed or deleted, even directly in the database. An entry is undone by a reversal entry that points at the original; a reversal counts as the opposite in balances and totals. An entry can be reversed once; a reversal cannot be reversed. Accounts and categories are never deleted; an account can be closed only when its balance is zero. An account can never go below zero (checked when the request is made and again when it is approved, with the accounts locked).

### D-142 Money out goes through the Approval Centre
Expenses, transfers between accounts and reversals are requests (type `FINANCE_PAYMENT`) and post to the ledger only when approved. The route is the requester's department approval chain, falling back to the Executive Director when none is set. The risk tier comes from the TZS policy exactly like a general request: **every payment is HIGH risk until the Board or Executive Director has ratified the limits** (D-020, D-066, Slice 11), and categories marked as payroll are always HIGH once the policy lists payroll. A HIGH decision needs the approver's password again. Nobody approves their own request. The ledger records who requested and who approved.

### D-143 Income is recorded directly (SUPERSEDED by D-150)
The Finance Officer records money received straight into the ledger (audited, never edited, reversible only by approval). Reasoning: income does not spend money. **Owner may instead want income also approved** (a second person confirming receipts is a good control against hidden theft); that is a small change.

### D-144 Who sees finance
`finance` VIEW: Finance Officer, Executive Director, Board Member. Record and request (CREATE) and set up accounts and categories (EDIT): Finance Officer only. Export (CSV): Finance Officer and Executive Director; every export is audited (row count and filters) and cells that could run as spreadsheet formulas are neutralised. Others (Welfare, Education, Medical, HR, Administrator) have no access. Receipts and invoices attach to ledger entries (encrypted, virus-scanned, finance key).

### D-145 Opening balances are unreconciled
Opening balances are typed in by the Finance Officer when an account is added; the screens say so. There is no bank reconciliation yet. The starting category list (Donations, Grants, Fundraising, Food and supplies, Utilities, School costs, Medical costs, Salaries, Transport, Maintenance and others) is only a convenience and is editable.

### D-146 Not built (open)
Budgets and budget-versus-actual, bank reconciliation, payroll (belongs with HR), donor ledgers and restricted funds (Donors), purchase orders (Procurement), multi-currency, offline entry of financial transactions (will arrive as pending when built, rule 14), VAT or tax reports, audited financial statements (balance sheet, cash-flow).


## Owner approval decisions of 2026-12-20 (D-147 to D-150)

### D-147 Finance Approver role
New role `FINANCE_APPROVER`: finance VIEW (all) plus the standard approver rights (approvals VIEW/APPROVE/REJECT on requests assigned to them). It cannot record income or request payments. Added by migration rbac 0008 (reversible). Nobody is assigned to it yet.

### D-148 Payment approval route (provisional until the Board ratifies)
Proposed structure, for the Board: up to TZS 200,000 Head of department; 200,001 to 2,000,000 Head and Finance Approver; 2,000,001 to 10,000,000 Executive Director and Finance Approver; above 10,000,000 the Board. Stored as a `DelegationPolicy`. **Proposing does not activate it.** Only a Board Member can approve the proposal (the Executive Director cannot). Until a structure is active, payments keep the existing route (department chain, Executive Director fallback) and the existing high-risk rules. Nobody approves their own request. **Out-of-budget** spending moves up one level; because no budget module exists yet, the requester declares it (with a required note), which is a limitation. Screen: Approval Centre > Payment approval route.

### D-149 TZS limits and grading scales
* TZS limits: unchanged mechanism (D-066). All payments stay high risk until ratified; a proposal activates nothing; the approver re-enters their password. Note: under D-066 the Executive Director or the Board can ratify today. If the owner wants only the Board, say so and it is a small change.
* Grading scales (replaces the open point in D-140): the Education Officer *proposes*; the scale is `PROPOSED` and unused until the Executive Director approves it (the proposer cannot). Rejected scales never become active. One open proposal at a time. Earlier versions and the grades already given are never altered. The first scale also needs approval.

### D-150 Income must be independently verified
Recording income now creates an approval request (`FINANCE_PAYMENT`, kind income). It is not in the ledger or balance until a Finance Approver or the Executive Director, who is not the recorder, approves it, and the receipt or bank statement is attached to the request (approval is refused without it). Rejected income never posts.

## Slice 17: Human Resources (decisions D-151 to D-155)

Owner direction (2026-12-20/21): "Slice 17". The design below is the developer's proposal; D-121 (HR sees the staff directory and employment records, not the system user list) is applied.

### D-151 Two tiers of employee information
Basic record (name, number EMP-YYYY-NNNN, department, post, job title, type, dates, status, phone, email): `hr` VIEW. Personal tier (date of birth, national ID, address, next of kin, bank details) is a separate table and needs `hr` EDIT. So the Executive Director sees the directory but not the personal tier; Administrator, Finance, Welfare and the Auditor see nothing in HR. Opening the personal tier is audited every time; audit entries hold the employee number and field *names*, never values. Employees, personal rows and leave cannot be deleted (database trigger). HR documents attach to the employee (HR EDIT key only). The personal tier is permission-controlled but **not encrypted field-by-field in the database** (open point for the data-protection review).

### D-152 Ending employment
HR Officer ends employment with a last day and a reason; the record is kept and then read-only. Open leave must be settled first. **Open for the owner:** ending employment is a direct HR action here; the owner may want Executive Director approval.

### D-153 Leave
Leave types are configurable (seeded: Annual 28 days, Sick, Maternity, Paternity, Compassionate, Unpaid; the 28 days is a starting value for the Home to confirm, not legal advice). The server counts working days (Monday to Friday; public holidays are not known yet), refuses overlaps, leave before employment, leave across a year end and leave above the yearly entitlement. The HR Officer files leave on behalf of an employee; it becomes a `LEAVE_REQUEST` in the Approval Centre, routed to the head of the employee's department, escalating to the Executive Director when that head is the employee or the post is vacant. The employee can never decide their own leave, nor can the person who filed it. The reason stays in the HR record, not in the approval request. Rejected or cancelled leave gives the days back.

### D-154 Linking an employee to a login
Optional: HR types the system username to link an account (needed so the employee cannot approve their own leave). HR never sees the user list; only departments and posts names are offered for the form.

### D-155 Not built (open)
Payroll, staff self-service leave ("my leave"), public-holiday calendar, contracts workflow and renewals, performance reviews, staff training records, attendance/timesheets, leave carry-over, reports, offline use (HR is online only).

## Additional governance decisions of 2026-12-21 (D-156 to D-160)

### D-156 TZS limits: who may approve, and what is recorded
D-066 stands: the Executive Director or a Board Member may approve the TZS limits; a proposer never approves their own proposal. Activation now records the approver, the **capacity** (`BOARD` or `EXECUTIVE_DIRECTOR`), the decision date and the approved limits (on the policy row and in the `TZS_POLICY_ACTIVATED` audit event); the same capacity is recorded for the payment approval route (Board only). Nothing unratified is active: the unratified default keeps every payment high risk, and the payment route keeps the department chain and Executive Director fallback until the Board ratifies a route.

### D-157 Ending employment
Employer-initiated endings (Dismissed, Redundancy, Other) are requested by HR with a written statement of the grounds and the fair procedure followed (at least 20 characters; documents can be attached to the request and the employee record). They take effect only when the Executive Director approves; if the employee is the Executive Director, only the Board's designated representative can decide it. If no representative is designated the request is refused, never passed to the Executive Director. The employee's own account can never decide it. Employment continues until approval; open leave is cancelled on approval; a rejection changes nothing and a new request may follow. Resignation, retirement, contract end and death are recorded directly by HR. Lawfulness and procedure are the employer's responsibility; the system records the process, it does not judge it.

### D-158 Annual leave
Annual leave is the statutory baseline of **28 paid calendar days per 12-month leave cycle** (counted from the employee's start-date anniversary), weekends and public holidays inside the leave included. The entitlement cannot be set below 28; a higher entitlement is allowed where the Home's approved staff policy provides one. The statutory type cannot be renamed, switched off or changed to working-day counting. Leave cannot cross a cycle boundary (split into two requests). Other leave types are still counted in working days. **The Home's staff policy is not yet confirmed**, so the configuration is provisional until it is.

### D-159 Role assignments are not appointments until the Executive Director confirms them
The system assigns nobody to the Finance Approver or HR Officer roles, and does not set department heads or reporting lines. Until the Executive Director confirms in writing (a) the named Finance Approver, (b) the named HR Officer, (c) the real departments and their heads, and (d) the reporting lines and delegated approval authority, any assignment made in the system is a set-up for testing and is not an approved appointment. See ADMIN_SETUP section 28.

### D-160 Ratification outstanding
The TZS limits and the financial approval route remain provisional until the Board and/or Executive Director (per D-066) approve them in the Approval Centre.

## Slice 18: Procurement and Stores (D-161 to D-166)

Owner direction (2026-12-21): "Slice 18". The design below is the developer's proposal for review.

### D-161 Stock is a ledger
`StockMovement` is append-only (database trigger, truncate refused). There is no editable "quantity on hand": stock is the sum of movements, computed under a row lock so it can never go below zero. Kinds: receipt, issue (needs a department and a stated purpose), return, adjustment. Items are archived, never deleted.

### D-162 Procurement chain and separation of duties
Requisition, order and goods receipt are three steps with three different people. A requisition (raised by procurement staff or a storekeeper) is a `PURCHASE_REQUISITION` in the Approval Centre, decided by the head of the requesting department (Executive Director if the head is the requester or the post is vacant). Whoever raised it cannot place the order; whoever placed the order cannot receive the goods; the server refuses both. Suppliers, requisitions, orders and receipts are never deleted (database triggers). Orders cannot be cancelled once any goods arrived.

### D-163 Price tolerance
An order may cost up to 10% more than the approved estimate; beyond that a new requisition is needed. A provisional figure for the Board to confirm. Each requisition has exactly one order (no split orders yet).

### D-164 Goods received
Only the stores key (Storekeeper) records goods received. Lines linked to a stock item add to stock under the receipt number; lines for things that are not stock (equipment, services) are receipted only. Over-receipt is refused; partial deliveries are tracked.

### D-165 Stock adjustments
Count corrections and write-offs are never applied by the person who raises them: `STOCK_ADJUSTMENT` always goes to the Executive Director (system type, high risk, password re-entry). Only approval posts the movement.

### D-166 Risk of requisitions and what is not connected
A requisition carries its estimated amount, so its risk follows the TZS limits: HIGH until the Board ratifies them (password re-entry applies). Payment is **not** linked: the Finance Officer requests payment separately; an order does not create a payment, and a payment is not checked against an order (open for the owner).

## Procurement and Stores decisions (owner, 2026-12-22): D-167 to D-171

These change or complete D-162 to D-166. Where D-166 says payment is not linked, D-169 replaces it.

### D-167 Order tolerance and splitting
An order may cost up to **10%** over its approved requisition estimate. Above that it cannot be placed: the Procurement Officer sends a "higher total" request (`ORDER_VARIANCE`) to the Approval Centre, decided by the head of the requesting department (not the requester); only on approval is the higher ceiling recorded on the requisition and the order allowed. One order per approved requisition. To stop purchases being split to avoid controls, the quotation tier is worked out on the order **plus other non-cancelled orders to the same supplier for the same department in the previous 30 days**.

### D-168 Competing quotations (provisional until the Home confirms)
Tiers on the (aggregated) order total: up to TZS 100,000, one quotation or a documented market-price check; TZS 100,001 to 500,000, at least two written quotations; above TZS 500,000, at least three written quotations. A written quotation needs its document attached; a market check needs a description. The chosen supplier must have quoted; if it is not the lowest, a reason is recorded on the order. Emergency and sole-source purchases need a documented justification and are decided by the Executive Director only (`QUOTATION_EXCEPTION`). Thresholds are constants in `apps/procurement/policy.py`, shown on the Procurement screen as provisional. They are not editable on screen; changing them is a reviewed code change until the owner asks for a Board-editable setting.

### D-169 Payment control (replaces the "payment not linked" part of D-166)
Every expense payment request names the purchase order it pays, or says why it is not a purchase (payroll, utilities, statutory, refund, other with an explanation). A **normal** payment against an order needs: the order fully received (the Storekeeper's goods received note), no reported discrepancy, and the supplier's invoice attached to the approval request (checked again when the payment is approved, as for income evidence). Advance, deposit, service, part-delivery and discrepancy payments need an exception type and a documented reason (20 characters or more) and carry an Executive Director "payment exception" approval step (the sole step until the Board ratifies a delegation route; added or relabelled within it afterwards). Payments against an order, including open requests, cannot exceed the order total. Posted entries record the order (`LedgerEntry.purchase_order`, copied onto reversals so a reversal frees the amount). Cancelled orders cannot be paid.

### D-170 Role separation
The Procurement Officer (supplier sourcing, quotations, orders) and the Storekeeper (independent receipt, stock records, discrepancy reports) cannot be the same person: the server refuses to assign either role to someone who holds the other (`CONFLICTING_ROLES`). Nobody approves or confirms their own part: the requisition raiser cannot place its order, the order issuer cannot receive its goods, the payment approver is never the requester, and the person who records quotations does not decide exceptions or variances. The Storekeeper records a discrepancy note on the goods received note; it is audited and forces any payment to be an exception.

### D-171 Assignments
No Procurement Officer or Storekeeper has been assigned. Until the Executive Director confirms in writing the named people, a role assignment is not an appointment (as D-159). Existing roles in the seeded demo data are test fixtures only.

## Slice 19: Donors (D-172 to D-176)

Owner direction (2026-12-22): "Lets move to Slice 19 (Donors)". The design below is the developer's proposal for review.

### D-172 A gift is real only when Finance says so
The Donor Relations Officer records donors, pledges, gifts and communications. A gift starts as "Recorded, waiting for Finance" and is **not counted**. The Finance Officer raises the income for it (the income form can name the gift; the amount must match exactly, one income request per gift). The existing income rule applies unchanged (D-150): someone other than the recorder verifies it against attached evidence. Only when it is posted does the gift become **Confirmed**, with the ledger entry number. If the income is refused or withdrawn the gift returns to "waiting". A gift not yet sent to Finance can be voided with a reason; confirmed money is corrected in Finance by reversal, never from the donor side. The Donor Relations Officer holds no finance permissions, so one person cannot both record a gift and verify the money.

### D-173 New role, nobody assigned
A seeded role `DONOR_RELATIONS_OFFICER` (donors view, create, edit). Existing donor access is unchanged (view for Board, Executive Director, Finance Officer, Project Manager). As with D-159, **no one is assigned**: the Executive Director must name the person before the role is granted.

### D-174 Restricted gifts
A donor may designate a gift or pledge for a purpose. The system records it and reports restricted and unrestricted totals separately. A gift under a restricted pledge inherits the purpose. **Not built:** enforcing that restricted money is only spent on that purpose (there is no budget or fund accounting). This is stated on the screen and in STATUS.

### D-175 Donor privacy
Donor records are CONFIDENTIAL and online-only; no donor data is cached on devices. Lists show names only; contact details appear on the donor's own page. Audit entries carry donor numbers and amounts, never names or contact details. A "prefers anonymity" flag is recorded for any future report or publication (nothing publishes donor names today). Donor rows are never deleted (archive only), and the communication log cannot be edited or deleted (database triggers). The screens warn staff not to enter information about children; the system cannot check free text, so this is a rule for staff.

### D-176 Contact consent and pledges
Impact reports and appeals can only be logged for a donor who has consented to contact (consent date recorded); thank-yous and receipts, which answer a gift, are always allowed. Pledges show received and outstanding amounts (from confirmed gifts only) and overdue pledges are counted. A pledge is cancelled with a reason, never deleted.

## Owner decisions on Slice 19 (2026-12-29): D-177 to D-179

### D-177 Donor Relations Officer approved as designed
The role stays as built (D-173). Donor relationship management stays separate from Finance: Finance Officers verify and record the actual receipts (D-172). The assignee is still to be named by the Executive Director.

### D-178 Procurement thresholds and tolerance approved provisionally
The quotation tiers (D-168) and the 10% tolerance (D-167) are approved provisionally, subject to formal confirmation by the Home. An order above the tolerance returns for approval before placement (already enforced). The screen keeps the "provisional" label until the Home confirms.

### D-179 Restricted-fund spending: later phase, in this order
(1) fund tagging, (2) budgets and fund accounting, (3) automatic spending controls and restrictions. Until then restricted gifts are only recorded and reported (D-174), and project budgets (D-182) are planning figures that do not block spending. Not built yet.

## Slice 20: Projects (D-180 to D-183)

The order of slices in CLAUDE.md puts Projects after Donors. The design below is the developer's proposal for review.

### D-180 Start and closure are decided by the Executive Director
The Project Manager plans a project (title, objective, dates, planned budget, estimated number of beneficiaries, milestones) as **Planned**. Starting it needs at least one milestone and an Executive Director approval in the Approval Centre (`PROJECT_START`); closing it, as completed or ended early, needs a closing note (20 characters or more) and the Executive Director's approval (`PROJECT_CLOSURE`). A project cannot be completed with a pending milestone. A refused request leaves the project as it was. A planned project that never started can be cancelled with a reason. A closed project is final. Putting a running project on hold and resuming it need a reason and are logged in the progress log.

### D-181 Milestones, progress log, no children named
Milestones are completed only while the project is active; dropping one needs a reason. Overdue milestones are flagged and counted. Progress notes (with an optional percent complete) are append-only (database trigger). Project rows are never deleted. Project records hold no child identities: only an estimated number of beneficiaries. The screen says so; free text cannot be checked by the system.

### D-182 Spending tagged to a project is reporting only
A Finance expense request can name a running project. The posted ledger entry carries the project, reversals carry it too, and the project shows money charged to date (net of reversals). Planned and closed projects cannot be charged. **The budget is a planning figure: spending above it is not blocked** (see D-179). The project's manager has no finance permission: Finance Officers record and the usual approvals decide the payment.

### D-183 Roles
Project Manager (seeded earlier): view, create, edit. Board and Executive Director: view. No one is assigned the Project Manager role; the Executive Director must confirm the named person (as D-159). The dashboard's "Active projects" is now a live count once any project exists. **Not built:** project team members and tasks, project risk log, funder links, project documents, department scoping of project access.
