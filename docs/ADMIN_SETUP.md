# TCOS administrator setup

This file grows with each slice. It covers what an administrator must do to run TCOS safely.

## 1. Secrets in `.env`

Copy `.env.example` to `.env` and fill in the values. Never share or commit `.env`.

| Setting | What it is |
|---|---|
| `POSTGRES_PASSWORD` | Password of the database owner. Used only to migrate and set up roles. |
| `TCOS_APP_DB_PASSWORD` | Password of the restricted account the running server uses. Different from the owner's. |

Generate each with `openssl rand -hex 24`. Use letters and digits only (16 to 128 characters).

## 2. Why the server has its own database account

The audit log is evidence of who did what. To keep it trustworthy, the running server connects as `tcos_app`, which can read and add to the audit log but cannot change or remove anything in it, and cannot change the migration history. Docker Compose does this for you on every start:

1. Run migrations as the owner.
2. Run `manage.py setup_database_roles` (creates or refreshes `tcos_app`; safe to repeat).
3. Start the server as `tcos_app`.

Commands you run yourself, such as `docker compose exec backend python manage.py create_initial_admin`, use the owner account.

If you change `TCOS_APP_DB_PASSWORD`, restart the stack; the role's password is updated on start.

## 3. Checking the audit log is intact

```bash
docker compose exec backend python manage.py verify_audit_chain
```

It prints "Audit chain intact" with the number of events and a **head hash**, or names the first event that was altered or removed.

Recommended: record the head hash somewhere outside the server (for example in the monthly report to the board). The chain detects any later edit, deletion or reordering. A person with full database superuser access could rewrite the whole chain, and an off-site head hash is what exposes that.

## 4. Who can see the audit log

By default only the Administrator and the Executive Director can view it. Nobody can export it. To allow export, open **Roles and permissions**, choose a role, and set **Audit Log: Export**. Exports are recorded in the log themselves.

## 5. Setting up the organisation

Open **Organisation** in the menu (you need Administration access).

1. The system starts with twelve departments, one for each part of TCOS, and a head position for each, with an Executive Director position at the top. Treat these as a starting point: rename, nest or archive them to match the real home.
2. Under **Positions**, add the posts that exist (for example Cook, Matron, Teacher) and who each one reports to.
3. Under **Staff**, assign each person to a position. A person's first assignment is their **main** one: it decides which department's records they can reach if their role is limited to their department. To move someone, use **Transfer**; to give them extra duties, assign another position (it stays additional).
4. Under **Departments**, name each head. A head must already hold a position in that department.
5. Under **Approval chains**, set who approves requests from each department, in order. These are stored now and start to be used when the Approval Centre is added.

Archiving is blocked while people or reporting lines depend on a record; the screen says what to change first. Everything you change is recorded in the audit log.

You can re-create any missing starting departments with `docker compose exec backend python manage.py seed_organisation`. It never changes what you have edited.

## 6. Approvals, sensitive roles and TZS limits (Slice 5)

- **First Executive Director or Board Member.** Sensitive roles need another person's approval, so the first holders must be given from the server console: `python manage.py grant_role_from_console USERNAME EXECUTIVE_DIRECTOR --reason "Initial setup"`. It is audited. Do the same for at least one `BOARD_MEMBER`: the Administrator, Executive Director and Board Member roles can only be approved by a Board Member.
- **Giving a sensitive role later:** an administrator raises a role-grant request (Approvals, "Grant a sensitive role"); a different person approves it. The roles screen shows which roles are sensitive and why.
- **Approval routes:** set a chain per department (Organisation, Approval chains). Without one, requests go to the Executive Director.
- **TZS limits:** open Approvals, Limits. The numbers shown are provisional and **not ratified**. Propose the real ones; an Executive Director or Board Member who did not propose them approves.
- **Access review:** Administration, Access review. Check it regularly. Set `TCOS_HOSTING_REGION` once the hosting region is decided.
- **Also see** `docs/DATA_SOVEREIGNTY.md`.

## 7. Users and dashboards (Slice 6)

- **Users:** Administration, Users. Create a person, then give them a role (sensitive roles through the Approval Centre) and a main post in Organisation, which sets their department.
- **First sign-in:** the new person gets a temporary password from the screen, shown once. Pass it on privately (in person or a call, not a group chat). They must change it at first sign-in.
- **Someone leaves:** deactivate the account; their sessions end at once. Accounts are never deleted, so history stays correct.
- **Locked out:** open the person and press "Clear sign-in lockout".
- **Forgotten password of someone with a sensitive role** (Administrator, Executive Director, Board Member, Finance Officer and so on): not possible from the screen, by design (D-072). Ask the server operator until reset by e-mail arrives.
- **Dashboard numbers:** figures marked "Reference figure (not yet verified)" are the starting figures from the institution (85 children, 42 residential, 43 outreach, 15 employees), not counted from records. Employees become a live count once staff posts are entered.
- **Printing:** use the Print button on the users list, the dashboard and the department dashboard.

## 8. Password reset, two-factor and files (Slice 7)

**Keys and addresses in `.env`.** Production will not start without `TCOS_ENCRYPTION_KEY` (generate: `python -c "import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`). Store a copy safely, apart from database backups: if it is lost, everyone must set two-factor up again. Set `TCOS_PUBLIC_URL` to the address people open (for example `https://tcos.example.org`), because it is used in the reset e-mail links.

**E-mail.** Development prints e-mails in the server console (`docker compose logs backend`), which is how you read a reset link while testing. For real e-mail set these in `.env` (values come from your e-mail provider):

```
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.org
EMAIL_PORT=587
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
EMAIL_USE_TLS=true
DEFAULT_FROM_EMAIL=TCOS <no-reply@example.org>
```

Reset e-mails are sent in the background; a failure to send is written to the server log without the address or link. Real SMTP delivery has **not** been tested.

**Forgotten password.** People use "Forgot your password?" on the sign-in page. An administrator can press **Send a password reset link** on a person's page. Nobody, including administrators, can set or see another person's new password.

**Two-factor.** People turn it on under **My account**. To **require** it for a role, open Administration, Roles, choose the role and tick "Require two-factor sign-in". Holders must set it up before they can use anything else. **Lost phone:** an administrator can press **Reset two-factor sign-in** on the person's page. For people holding a sensitive role this is refused; the server operator runs `docker compose exec backend python manage.py reset_two_factor <username>`.

**Files.** Allowed types and size: `TCOS_UPLOAD_ALLOWED_TYPES`, `TCOS_UPLOAD_MAX_BYTES` (default 10 MB). The store is the Docker volume `tcos_private_files` (outside the code folder, never served by the web server): **back it up together with the database.** Virus scanning is off unless `TCOS_CLAMAV_HOST` points to a ClamAV daemon; the screen shows "not virus-scanned" on files until then.

**New accounts.** The one-time temporary password shown when you create an account must be given privately. A sensitive role cannot be granted to an account until the person has signed in and replaced that password (D-077).

## 9. Registering devices (Slice 8)

Only a registered device can ever work offline; any browser can still sign in online.

1. **Administration, Devices, Register a device.** Give it a name, type and (usually) the person. The one-time code appears **once**; give it to the person privately. It works once and expires in 24 hours (`TCOS_DEVICE_ENROLMENT_HOURS`). **New code** issues another and cancels the old one.
2. The person signs in on the device, opens **My account, Registered devices**, enters the code and presses **Register this device**. The browser creates a key that cannot be copied out; only its public half reaches the server.
3. **Lost or stolen:** the person suspends it under My account, or an Administrator or the Executive Director **revokes** it with a reason. The device is signed out immediately and told to erase its data when it next connects. A revoked device must be registered again.
4. **Reactivating** a suspended or expired device is done only by an Administrator, after checking the person's identity (in person or by a trusted call). Record how in the note. You cannot reactivate your own device.
5. **Lease:** a device must contact the server every 7 days (`TCOS_DEVICE_LEASE_DAYS`) or it expires. **Extend lease** gives up to 30 more days.
6. **Held changes:** anything a blocked device sent is under Administration, Held changes. A person who is not the device's user, and did not register or block it, accepts or discards each. Nothing is applied yet (Slice 9).
7. **HTTPS is required in production.** The browser's cryptography is unavailable on plain HTTP (except on `localhost`).

Settings: `TCOS_DEVICE_LEASE_DAYS` (7), `TCOS_DEVICE_ENROLMENT_HOURS` (24), `TCOS_DEVICE_CHALLENGE_SECONDS` (120), `TCOS_INACTIVITY_LOCK_SECONDS` (300).

**Existing installs:** after updating, grant the new permissions by running migrations (done at start-up). The Administrator and Executive Director roles receive the default device grants; edit them under Roles if the Board decides otherwise.

## 10. Governance rules (D-095 to D-099)

- **Two-factor is now compulsory** for anyone whose roles carry sensitive access (children, welfare, medical, finance, HR, users, audit, devices, sync review, education, export/delete/manage-users, wide decision rights), for department heads and for the Board representative. Existing administrators and the Executive Director will be asked to set it up at next sign-in and can do nothing else until they have. Do this first, on a phone you control.
- **Resetting someone's two-factor**: open their user page, "Request a two-factor reset", give how you confirmed their identity and why. The Executive Director approves it. For the Executive Director's own reset, the **designated Board representative** approves. The server console command `reset_two_factor` is the last resort if nobody can approve; it is audited.
- **Designating the Board representative**: Approval Centre, "Board representative". An Administrator or a Board Member asks; a *different* Board Member approves. At least two Board Members are needed. Set dates, and end it from the same screen.
- **Verifying reference figures**: Administration, "Reference figures". The Executive Director verifies, then a Board Member (independent reviewer) verifies separately, each stating what they checked and entering their password. Changing a number cancels the verifications. Until both are done the figure shows as unverified.
- **Directory**: Board Members see name, position and department only.
- None of this approves using real children's, staff, medical or financial data in production: malware scanning, encryption at rest and backup/restore testing must be finished first (Slice 12).

## 11. Synchronisation (Slice 9)

Run `python manage.py setup_database_roles` again after upgrading so the new history tables are append-only for the application role. A person can sync only from a device registered to them and signed in on that device. Administrators with the "sync review" permission see everyone's synchronisation history at `/api/v1/sync/history/all/` and `/api/v1/sync/mutations/all/`. Limits can be set with `TCOS_SYNC_PAGE_SIZE`, `TCOS_SYNC_MAX_MUTATIONS`, `TCOS_SYNC_MAX_BODY_BYTES` and `TCOS_SYNC_MAX_REQUESTS_PER_MINUTE`.

## 12. Working offline (Slice 10)

1. An Administrator registers the device and gives the person a one-time code (section 9). The person signs in, opens **My account**, enters the code under "Registered devices", then signs out and signs in again. That second sign-in creates the encrypted local store on this device.
2. **Install as an app.** Chrome or Edge: use "Install" in the address bar. iPhone: open the site in Safari, Share, **Add to Home Screen**. Android Chrome: menu, Install app. The app needs the site to be opened online once before it can start offline.
3. Offline, the person can raise, edit and submit general requests. They show as "Waiting to sync" and are sent when the connection returns. Approving and rejecting need a connection.
4. The app locks after the inactivity time (default 5 minutes) and needs the password. After 10 wrong passwords in a row the local data is erased. If the device stays offline longer than its lease (default 7 days) the data is erased too.
5. **Warn staff:** changes not yet synchronised exist only on that device. They are lost if the password is forgotten, the data is cleared, or the device is revoked. Ask people to connect as soon as they can.
6. Revoking or suspending a device (section 9) makes it erase its local data the next time it reaches the server. A device that never reconnects keeps its encrypted data until its lease runs out; this is why a lost device should also have its owner's password reset.
7. On a shared computer choose "Clear and sign out".
8. Known limits: iPhone Safari may discard stored data for apps not opened for some weeks and does not sync in the background. Open the app and let it finish syncing before relying on it.

## 13. Approval and financial controls for offline work (Slice 11)

1. **Nothing is approved from a device.** Approve, reject, review and cancel always need a live connection. A device that tries (by any route) is told so and nothing changes.
2. **Offline requests** arrive as submitted, are never approved automatically, and go to the approvers who hold the post **when the request reaches the server**. If the organisation chart changed while the device was offline, the new approvers are used. Approvers get a notice saying the request arrived from an offline device.
3. **Risk levels.** Until the Board or the Executive Director ratifies real TZS limits (Approval Centre, Limits), every request that has an amount is treated as high risk. Please agree the thresholds with the owner and propose them; the screen shows "Provisional" until then.
4. **High-risk decisions** ask the approver to confirm it is them: their password or a current authenticator code, with the decision. They may confirm once and decide within 5 minutes (`TCOS_REAUTH_MINUTES`).
5. **Held changes** (Administration, Held changes). A reviewer who is not the device's user and did not register, suspend or revoke it can inspect what the change would do. **Accept and apply** runs it through the normal checks; if it cannot be applied it stays held with the reason, and can be discarded with a reason. Review a create before the changes that depend on it. A held approval or rejection can never be applied; discard it.

## 14. Not covered yet

Backup and restore procedures, file encryption at rest and malware scanning arrive in Slice 12 and are **required before real sensitive data is stored** (D-088).
