# Phase 1 Deploy Runbook (Laptop)

This runbook covers how to deploy, keep safe, and upgrade Kanakkupilla on one laptop (Phase 1, ARCHITECTURE 14.2). It is written for the owner, who is a developer but may not have seen the repository before. The README has the commands in order. This runbook adds the checks, the secrets rules, the upgrade steps, and the limits.

## Limits you must know first

**Real data does not go in until the backup and restore drill passes.**

- Milestone M0 has no backup. Backups to off-site storage and a passing restore test arrive in M1 (AD-30, ARCHITECTURE 16, DELIVERY M1).
- Until then, treat the stack as disposable. Enter synthetic data only. Do not enter real financial data, and do not rely on anything you enter.
- After the drill passes, migrations are forward-only (ARCHITECTURE 7.9). From then on, an upgrade cannot be rolled back by running an older image.

**A single Compose host has no high availability (CMP-09).**

- A host or container failure can interrupt service. Compose restarts a failed container (`restart: unless-stopped`). It does not move the service to another machine, and it does not protect against a lost disk.
- Recovery depends on backups and on a clean restore host. Backups arrive in M1. Until then, a lost host means lost data.
- This runbook does not claim high availability. Do not describe the stack as highly available.

## First deploy

The README has the commands. In short:

1. `make setup-secrets ENV=prod`
2. `cp -n infra/compose/env/prod.env.example infra/compose/env/prod.env`. Then set `KANAKKU_SECRETS_GID` in `prod.env` to the output of `id -g` (see Secrets below).
3. `make build`
4. `make up`
5. `make create-owner LOGIN=<name>`. Store the authenticator secret and the 10 recovery codes it prints. They are shown once.
6. Trust the Caddy local CA, then open `https://kanakku.localhost`.

Then work through the host checklist below.

## Host checklist (SECURITY 6, Phase 1)

Tick each item before you rely on the stack.

- [ ] **Full-disk encryption is on.** Check it in the operating system settings. The database volume, the secret files, and the Caddy CA key live on this disk.
- [ ] **Automatic screen lock is on.** A laptop that is open and unlocked gives access to a signed-in session.
- [ ] **Caddy binds to `127.0.0.1` only.** `docker ps --filter label=com.docker.compose.project=kanakku-prod --format '{{.Names}}  {{.Ports}}'` must show published ports only on `127.0.0.1:80` and `127.0.0.1:443`, and only for `caddy`. `KANAKKU_BIND_ADDRESS` in `infra/compose/env/prod.env` must be `127.0.0.1`. `make lint-infra` checks this rule in the Compose files.
- [ ] **The Caddy local CA is trusted in the browser.** The address bar shows a valid certificate for `kanakku.localhost`. You have not clicked through a certificate warning. The README shows how to copy `/data/caddy/pki/authorities/local/root.crt` out of the `caddy` container and trust it.
- [ ] **Development and production are separate Compose projects with separate secrets.** `kanakku-dev` and `kanakku-prod` use different volumes, secret directories (`infra/secrets/dev` and `infra/secrets/prod`), and host names (`dev.kanakku.localhost` and `kanakku.localhost`). Development holds synthetic data only. Never point it at production volumes (ARCHITECTURE 14.2).

## Secrets

`make setup-secrets ENV=prod` creates one password file for each database role, a superuser password file, and `app_encryption_key`, under `infra/secrets/prod/`. The directory is mode 0700 and each file is mode 0640. The command never overwrites a file. The files are ignored by Git. Never commit them, paste them into a chat or a ticket, or put them in an image.

**Why 0640, and `KANAKKU_SECRETS_GID`.**

- Compose mounts each secret file into its container as it is on the host: same owner, same group, same mode. On a native Docker Engine (a Linux host without Docker Desktop, and CI), the container user reads the file only if those permissions allow it. The API runs as uid 10001, not as you.
- So the files are readable by their group, which is your primary group. The `api` and `migrate` containers join that group. `KANAKKU_SECRETS_GID` in `prod.env` names it: set it to the output of `id -g` for the user who ran `make setup-secrets`.
- The `postgres` container does not need the group. Its entrypoint copies the secrets as root into a memory-only directory that only the `postgres` user can read, then drops privileges.
- No other user of the laptop can read the files, because the directory is 0700.
- `make up` and `make dev` check all of this before they start a stack. If a file has the wrong mode, or `KANAKKU_SECRETS_GID` is wrong, they stop and print what to change. Docker Desktop hides these mistakes, so the check applies the native rules even there.
- Secrets created before this change are mode 0600. Run `make setup-secrets ENV=prod` again: it keeps every value and sets mode 0640.

**Keep an offline copy of `app_encryption_key`** (SECURITY 5, RCV-03).

- The file holds lines of the form `<version>:<base64 of 32 bytes>`. Store it in a password manager, or on an offline drive that is not this laptop.
- Without the key, encrypted fields cannot be read. In M0, that includes the owner's authenticator secret.
- Never store the copy inside a backup that it protects. Backups arrive in M1. Remember this rule when you set them up.
- If you rotate the key, add a new key version and keep the old one until a maintenance job has re-encrypted the data. Update your offline copy at the same time.

**Keep the recovery codes and the TOTP secret offline.** `make create-owner` prints both once. The server stores only the hashes of the codes and an encrypted copy of the secret. Nobody can show them again.

- A recovery code signs you in without the authenticator. It also revokes all your other sessions.
- A session that you open with a recovery code cannot pass step-up, because step-up needs a TOTP code. So that session cannot change the password, regenerate the recovery codes, or enrol a new authenticator.
- So store the TOTP secret (the `TOTP secret:` line) offline, next to the recovery codes. If you lose the authenticator device, add the secret to a new device. Then you can sign in and pass step-up as before.
- When you re-enrol TOTP or regenerate the recovery codes, the app shows new values once. Replace the offline copy with the new values at once. The old ones stop working.
- There is no command that resets the TOTP secret. Whether to add one is an open owner decision (see Open decisions below).

## Upgrade

1. Read the change list for the new revision. Look for migrations and for changes to `infra/compose/env/*.env.example`. If a new setting appears, add it to your `prod.env`.
2. Update the code: check out the new revision.
3. Rebuild the images: `make build`. The build checks that the images run as non-root and contain no AI libraries or test tools. Then run `make setup-secrets ENV=prod`. It creates any secret that the new version adds and sets the mode of the existing files. It never changes a value.
4. Start the new version: `make up`. It runs the `migrate` service first, so the database schema is updated before the new API starts. Then it replaces the API and Caddy containers and waits until they are healthy.
5. Check the result. `docker compose -p kanakku-prod --env-file infra/compose/env/prod.env -f infra/compose/compose.yaml ps` must show every service `healthy` (the `migrate` service shows `exited (0)`). Sign in, and open the security page.

Notes:

- There is no backup to restore from in M0, so an upgrade has no safety net yet. This is one more reason to keep real data out.
- If the migration fails, `make up` reports the failure. Read the `migrate` logs (`docker compose -p kanakku-prod --env-file infra/compose/env/prod.env -f infra/compose/compose.yaml logs migrate`). The logs hold no secrets, money values, or document text (SEC-10). Do not start the API against a half-migrated database.

## Operating notes

- Logs are JSON on standard output. Read them with `docker compose -p kanakku-prod --env-file infra/compose/env/prod.env -f infra/compose/compose.yaml logs -f api`. Pass the project name `-p kanakku-prod` on every Docker command, so you never touch another project's containers.
- Stop the stack with `make down`. The data lives in Docker volumes. Do not run `docker compose down -v` and do not delete a volume unless you mean to delete the data.
- Only Caddy publishes ports, on `127.0.0.1`: 443 for HTTPS and 80 for the redirect to HTTPS.
- Phase 2 (a home server over a private VPN, ARCHITECTURE 14.5) has its own checklist in SECURITY 6. The move can happen any time after M1, and it is a restore drill.

## Open decisions

These are not decided in the documents. Do not assume an answer. Each one has an owner.

| Decision | Where it is tracked | Needed by |
|---|---|---|
| The off-site backup service, account, and region (any S3-compatible service) | PRD 17 (Off-site backup service, Exact data-residence regions); ARCHITECTURE 17.1 | M1, before real data |
| Whether the session timeouts (30 minutes idle, 12 hours absolute) stay as they are | ARCHITECTURE 17.1; the defaults are in `prod.env.example` | M0 |
| Whether an admin command resets the TOTP secret after a lost authenticator, or the owner relies on the offline copy of the secret | ARCHITECTURE 11.2 (Step-up, open item) | Not set |
| Phase 2 hardware, including whether it has a GPU | ARCHITECTURE 17.1 | Before AI on private data at usable speed |
| Queue sizing, delivery dates, and the other items of PRD 17 | PRD 17; DELIVERY | Their own milestones |
