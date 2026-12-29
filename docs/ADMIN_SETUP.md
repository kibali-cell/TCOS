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

## 14. Installing TCOS from nothing (server, settings, first administrator)

**Server.** One Linux server (a virtual server is fine) with Docker and Docker Compose, a fixed address, and a domain name **registered to Tuleeni Orphans Home** (not to a person). Minimum to start: 2 CPU cores, 4 GB memory, 40 GB disk plus room for backups. Disk encryption (for example LUKS, or the provider's encrypted volumes) must be switched on: the application encrypts uploaded files and two-factor secrets itself, but the database files are protected only by the disk (see section 19). Put TLS (Caddy or nginx) in front; the site must be HTTPS only.

**Settings.** Copy `.env.example` to `.env` and fill it in. Never commit `.env`.

| Setting | Meaning |
|---|---|
| `DJANGO_SECRET_KEY` | At least 50 random characters. The server refuses to start without it. |
| `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | The institution's domain. The server refuses to start with an empty host list. |
| `TCOS_ENCRYPTION_KEY` | 32 random bytes, URL-safe base64 (`python -c "import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`). Encrypts two-factor secrets **and every uploaded file**. **If it is lost, the uploaded files and two-factor secrets cannot be recovered. Keep a sealed copy with the institution (section 20).** Do not change it once files exist. |
| `TCOS_CLAMAV_HOST`, `TCOS_CLAMAV_PORT` | The virus scanner. In production the server refuses to start without it. Docker: `docker compose --profile scan up -d`, then `TCOS_CLAMAV_HOST=clamav`. |
| `POSTGRES_PASSWORD`, `TCOS_APP_DB_PASSWORD` | Section 1. |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | Outgoing mail (below). |
| `TCOS_PUBLIC_URL` | The public web address, used in e-mail links. |
| `TCOS_HOSTING_REGION` | Where the data is hosted (shown for the data-sovereignty record). |
| `DJANGO_HSTS_*` | HSTS defaults to one year. `check --deploy` still warns about "include subdomains" and "preload"; both are left off on purpose, because turning them on affects every subdomain of the domain and cannot be undone quickly. Turn them on only once the owner is sure. |

**Mail (SMTP).** Set `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`. Use a mailbox owned by the institution (for example `no-reply@` on the institution's domain). Without SMTP, password-reset e-mails are only printed to the server log, so nobody can reset a password by e-mail. **Sending mail through a real server has not been tested in this build.**

**First administrator.** Run, once: `python manage.py migrate`, `python manage.py setup_database_roles` (section 2), `python manage.py seed_rbac`, `python manage.py seed_organisation`, then `python manage.py create_initial_admin`. There are no default accounts or passwords. Make the first account an institutional one, then create the second administrator (section 20) straight away.

**Departments, roles and users.** Sign in, then follow sections 5 to 7: departments and posts, who reports to whom, role permissions, users, and the roles each user holds. Check the "Who can see what" screen before adding real people.

**Updating.** Take a backup first (section 15). Pull the new version, `docker compose build`, `docker compose up -d`, then `python manage.py migrate` and `python manage.py setup_database_roles` (it is safe to repeat). Run `python manage.py verify_audit_chain`. Staff devices upgrade their local store by themselves on next opening; pending changes are kept.

## 15. Backups and restoring

**What is backed up.** `scripts/backup.sh` writes one folder per backup holding the whole database (including the audit log, the change log and the synchronisation history) and the private file store. Each file is encrypted with `age` to a **public** key. The server holds only the public key; the matching **private key is held by the institution** (section 20), away from the server, so a stolen server or stolen backup cannot read the other. A checksum list is written with each backup. Old backups are deleted after `BACKUP_KEEP_DAYS` (default 35).

1. On a trusted computer: `age-keygen -o tcos-backup.key`. Print the **public** key line (starts `age1`). Store `tcos-backup.key` as in section 20. Put the public key in `TCOS_BACKUP_AGE_RECIPIENT`.
2. Run daily from the server's scheduler (cron): `scripts/backup.sh` with `DATABASE_URL`, `BACKUP_DIR`, `TCOS_BACKUP_AGE_RECIPIENT` and `TCOS_PRIVATE_STORAGE_ROOT` set.
3. **Off-site copy (required).** A backup on the same server is not a backup. Copy `BACKUP_DIR` every day to an encrypted destination controlled by the institution. The owner's direction (D-125): **prefer a provider in Tanzania that passes due diligence; if that is not technically or commercially possible, use a reputable regional provider with documented data-transfer safeguards and a contract.** Whatever is chosen must meet all of these:
   * files are encrypted **before** they leave the server (the script already does this);
   * the copy job uses a **separate backup account and credentials**, never the production database or hosting login, with permission only to add new files;
   * encryption keys are kept apart from the backup files and from the hosting account;
   * multi-factor sign-in and access logging are switched on for the backup account;
   * a **recovery copy that an ordinary application administrator cannot change or delete** is kept (write-once/object-lock storage, or a second copy in an account only the custodians control);
   * a restore is rehearsed regularly and the date, who did it and the result are written down.
   Choosing and paying for the provider is an **institutional decision that is still open.**
4. **Test a restore every quarter, and after every upgrade.** An untested backup is not a backup.

**Restoring** (a new server, or after a failure): create an **empty** database and an empty file folder, then
`TARGET_DATABASE_URL=... AGE_IDENTITY_FILE=tcos-backup.key TARGET_STORAGE_ROOT=... TCOS_APP_DB_PASSWORD=... scripts/restore.sh <backup-folder>`.
The script refuses a database that already has tables, checks the checksums, restores, re-creates the restricted database account, then runs `sync_after_restore` and `verify_restore` (migrations, audit protection, change counter, files present).

**Devices after a restore.** Everything accepted after the last backup is **gone from the server**, and devices may be ahead of it. `sync_after_restore` makes every device pull a complete fresh copy on its next sync, so no device keeps data the server no longer has as if it were current. Changes still waiting in a device's queue are sent again normally. People who entered data after the last backup should be asked to check it. **Restore tested in this build:** a real backup was restored into a fresh database, and a device then resynchronised correctly (automated test `test_backup_restore.py`). Not tested: restore on the real server, or with the Docker images.

**Plain files from before Slice 12.** Run `python manage.py encrypt_stored_files` once; it converts older, unencrypted uploads and can be repeated safely.

## 16. Device registration, revocation, lost or stolen devices

Registering (section 9): an Administrator creates the device for a named person; the person enters the one-time code on that device. **Lost or stolen device, in this order:**
1. **Revoke it at once** (Administration, Devices, Revoke). Its sessions end, the server refuses it, and it erases its local data the moment it reaches the server.
2. **Reset the owner's password** and end their other sessions: a device that never reaches the server keeps its encrypted data until its lease runs out (default 7 days), and a strong password is what protects it until then.
3. Review **Held changes** (section 13): anything the device sent after it was lost is held, never applied.
4. Record the event in the audit log notes and tell the Executive Director. Register a replacement device when needed; a revoked device can never be reactivated.

## 17. Reviewing held changes and conflicts

* **Held changes** (Administration, Held changes): changes from a device that had been revoked, suspended or past its lease, or that failed the safety rules. The reviewer must not be the device's user or the person who registered, suspended or revoked it. Accept runs the normal checks; discard needs a reason. Held approvals and rejections can only be discarded.
* **Conflicts** (Sync history, Conflicts): two people changed the same record. Nothing is overwritten. The person chooses to keep the server's version or apply their own; financial and approval records are never settled automatically.

## 18. What staff must be told

Print and explain section 12 points 3 to 8. In short: work offline only on a registered, locked-screen device; connect as soon as you can; unsynchronised work exists only on that device; never share the password; report a lost device immediately; decisions (approve, reject, review) always need a connection.

## 19. Production conditions that are NOT met by the software alone

These must be arranged by the institution before real sensitive data is stored (D-088). Slice 12 built the software side; the rest is infrastructure and people.

| Condition | State |
|---|---|
| Disk or volume encryption of the server (database files) | **Open.** Not provided by the application; the institution's hosting must provide it. |
| Off-site encrypted backups (section 15) | Scripts built and restore tested; **the off-site storage and the daily job are not set up.** |
| Virus-scanner signature updates | The ClamAV container updates itself when it has internet access; check weekly that it is running. Tested against a real scanner with test signatures only, not a full signature set. |
| Real TZS approval limits (section 6) | **Open**: until ratified, every amount is high risk. |
| An iPhone/iPad tester named by the Executive Director | **Open.** Offline behaviour on Safari is untested. |
| Penetration test by a third party | **Not done.** The security review in `docs/TEST_REPORT.md` is the developer's own. |

## 20. Continuity: nobody should be indispensable

**Key custodians (owner direction, D-125).** Two positions hold the keys; neither person may be the only one able to recover the system:
* **Custodian 1: the Executive Director**, primary organisational key custodian.
* **Custodian 2: the Board Treasurer, or a Board representative formally appointed for this**, the independent recovery custodian.
The Executive Director and the Board must supply the **actual names** (record them in Board minutes) before set-up is complete. **No names are recorded in this repository and none have been supplied yet.**

**What the custodians hold, and how.** The backup private key (`tcos-backup.key`), `TCOS_ENCRYPTION_KEY` and any recovery key are kept under controlled, separately documented custody: each in a sealed envelope or hardware-encrypted store with a written log of who opened it and why. **Never e-mail a key, put it in a `.env` file, or keep it with the backups or on the server.** **Opening the recovery key needs both custodians together (dual authorisation).** Keep each secret in two places, held by different people. If the encryption key or the backup private key is lost, the uploaded files or the backups are lost for good.

**People and accounts.**
* At least **two Administrators** hold accounts at all times; the Executive Director knows who they are. Never share one account.
* The institution (not a person) holds the registrar, hosting, backup-provider and e-mail account details, registered to an institutional mailbox that at least two people can recover.
* When an Administrator leaves: deactivate their user, change every shared secret they knew, record it.

## 21. Roles added by the owner's decisions (Slice 12b)

* **Independent Auditor** (D-120). Appointed formally by the Board; the Board can replace them. Give the role through the Approval Centre like any sensitive role. The auditor can read the audit log, review held changes (section 17) and give the independent verification of reference figures. They cannot review a figure they changed, and cannot be the device's user or registrar for a held change. After upgrading an existing installation run `python manage.py migrate` (it creates the role); no account holds it until the Board appoints someone. Two-factor is compulsory for them.
* **Executive Director's own two-factor reset** goes to the designated Board representative, never to the Executive Director or by default to the auditor.
* **HR Officer** (D-121). Sees staff and employment records (the HR module). Does **not** see the system user list, roles, security settings, devices or the audit log. The upgrade removes the old user-list grant from the seeded HR role. If HR needs a person's contact details, use the existing limited people directory (name, post, department).
* **Donors** (D-122). There is no donor role yet. The rule is already by permission: an account with only its own donor information does not need two-factor; any account that can reach sensitive financial information, administrative functions or privileged data must use it, whatever the role is called.

## 22. Phase Two roles and who can see what (Slices 13 and 14)

* **Safeguarding Lead** (role `SAFEGUARDING_LEAD`): the Home's manager (D-130). Assign it to the post-holder; because it is a sensitive role the assignment goes through the Approval Centre. The lead opens the restricted register and, on each child's page, names the people (by username) who may see that child's restricted notes and concerns. Without a Safeguarding Lead nobody can read concerns raised by others.
* **Medical records** are visible only to people with the Medical Officer role (module `medical`). The Executive Director, welfare staff, the Safeguarding Lead, Education, the Administrator and HR do not see them. Grant the Medical Officer role only to clinical staff.
* Real children's records must not be entered until the child-protection and data-protection review, HTTPS and off-site backups are in place. Use fictional children for training.

## 23. Education records (Slice 15)

Education records are visible to the Education Officer (read and write) and the Executive Director (read only). Welfare staff, Medical, the Safeguarding Lead, the Administrator, HR and Finance do not see them. Add each school once under Education > Schools before enrolling children. Use fictional children for training; real records wait for the data-protection review, HTTPS and off-site backups.

## 24. Grading scale and assessment types (Education)

The Education Officer sets the Home's grading scale under Education > Grading: each grade and the percentage it starts at (the lowest must start at 0). Changing the scale makes a new version; grades already given keep the scale they were given under. Until a scale is set, results are saved with a score only. Social welfare staff can read education progress but not change it.

## 25. Finance (Slice 16)

1. Make sure the Finance department has its approval chain (Administration > Organisation) or payments will go to the Executive Director.
2. The Finance Officer adds each account (cash box, bank, mobile money) with its opening balance and date. Opening balances are not reconciled by the system; check them against statements.
3. Check the starting categories and add or adjust them.
4. Until the Board or Executive Director ratifies the TZS limits (Approval Centre > Limits), every payment is treated as high risk and the approver must re-enter their password. This is intended.
5. The Finance Officer, Executive Director and Board Member can read finance; only the Finance Officer records and requests. Exports are logged.
6. Use fictional figures for training; real financial data should wait for HTTPS and off-site backups.

## 26. Approval decisions for finance and grading

* **Finance Approver:** assign this role to the person(s) who verify income and co-approve mid-sized payments. Nobody holds it until you assign it.
* **Income:** the Finance Officer sends income for verification, then opens the request and attaches the receipt or bank statement. A Finance Approver or the Executive Director (not the recorder) approves it; only then does it enter the ledger.
* **Payment approval route:** Approval Centre > Payment approval route. An administrator proposes the TZS 200,000 / 2,000,000 / 10,000,000 structure; only a Board Member can activate it. Until then the old route and high-risk rule apply.
* **Grading scale:** the Education Officer proposes; the Executive Director approves in the Approval Centre. The old scale stays in use meanwhile.

## 27. Human Resources (Slice 17)

* Give the HR Officer role to the person who keeps staff records. The Executive Director sees the staff directory but not personal details (ID, address, next of kin, bank).
* Add each employee under Human Resources. Link the system username where the person has a login, so they can never approve their own leave.
* Make sure every department has a head set (Administration > Organisation); leave goes to that head, and to the Executive Director when there is none.
* Check the leave types and the 28-day annual starting value against the Home's policy and Tanzanian law before real use.
* Real staff data must wait for the data-protection review.

## 28. Confirmations needed before go-live (D-159, D-160)

Do not treat any of these as an approved appointment until the Executive Director has confirmed it in writing:
1. The named Finance Approver.
2. The named HR Officer.
3. The real departments and their heads (set in Administration > Organisation).
4. Reporting lines and delegated approval authority.
5. A designated Board representative (Administration > Board representatives), needed to decide an Executive Director's termination or two-factor reset.
6. The Home's approved staff leave policy (annual entitlement above 28 days, if any).
Then: the Board or the Executive Director approves the TZS limits and the Board approves the payment approval route in the Approval Centre.

Ending employment: dismissal, redundancy or "other" needs the grounds and procedure written down and the Executive Director's approval. Annual leave is counted in calendar days; other leave types in working days.

## 29. Procurement and Stores (Slice 18)

* Assign the Storekeeper role (stock, issues, goods received) and the Procurement Officer role (suppliers, orders). Use different people: the person who raises a requisition cannot place its order, and the person who places an order cannot receive its goods.
* Every department needs a head set (Administration > Organisation); requisitions are approved by that head.
* Add stock items first (with a unit and a reorder level), then raise requisitions that refer to them so received goods add to stock automatically.
* Stock corrections go to the Executive Director for approval.
* The 10% order price tolerance and the approval route are provisional until the Board confirms them (D-163).

## 30. Procurement and payment controls (22 Dec 2026 decisions)

1. **Name the people first.** The Executive Director must confirm in writing the Procurement Officer and the Storekeeper. Nobody has been assigned. They must be two different people; the system refuses to give one person both roles.
2. **Confirm the quotation thresholds** (provisional): one quotation or market check up to TZS 100,000; two written up to 500,000; three written above. Changing them needs a developer change.
3. **Paying a supplier.** The Finance Officer chooses the purchase order on the payment form. For a normal payment, the Storekeeper must already have recorded the goods received; after sending the request, attach the supplier's invoice on the request page. Advances, deposits, services and part deliveries need an exception reason and the Executive Director's approval.
4. **Emergency or sole-source buying.** The Procurement Officer sends an exception request with the justification; the Executive Director decides.

## 31. Donor management (Slice 19)

1. The Executive Director must confirm in writing who is the Donor Relations Officer. Nobody is assigned yet.
2. Recording a gift does not count it. After the donor officer records it, the Finance Officer chooses it in "Record income received" (the amount fills in), attaches the receipt or bank statement to the request, and someone else verifies it.
3. Do not type anything about children into donor records.
4. Only record consent when the donor has actually agreed to receive reports and appeals.

## 32. Project management (Slice 20)

1. The Executive Director must confirm in writing who is the Project Manager. Nobody is assigned yet.
2. A project is planned, given milestones, then sent to the Executive Director to start. It cannot be charged with expenses until it is running.
3. To charge an expense to a project, choose it on the Finance payment form. Budgets are for planning only; the system does not stop spending above the budget.
4. Never put a child's name in a project record.
