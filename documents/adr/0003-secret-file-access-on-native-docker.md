# ADR 0003: Read secret files through the host group, not through the owner or the world

| **Item** | **Value**                                                                  |
|----------|----------------------------------------------------------------------------|
| Status   | Accepted. Replaces the `0600` rule of the approved ARCHITECTURE 11.5, because a `0600` file is unreadable in a container on a native Docker Engine. |
| Date     | 11 December 2026                                                           |
| Decided  | The architect, during M0 (AD-36). The owner can override it.               |
| Rules    | SR-10 (secrets as files), SR-30 (non-root, no capabilities), CMP-04        |

## Context

ARCHITECTURE 11.5, as the owner approved it, said that secret files are mode `0600`. This ADR replaces that rule. Compose mounts a file secret into a container as it is on the host: the same owner, group and mode. Compose ignores the `uid`, `gid` and `mode` options of a file secret. On a native Docker Engine (a Linux host, and CI), a container user reads the file only if the ordinary permission bits allow it. The API runs as uid 10001, `postgres` as uid 999, and the files belong to the host user. So a `0600` file is unreadable in every container.

Docker Desktop hides this. Its file sharing shows every file as owned by the reader, so a stack that works there fails on a native engine. The first M0 build had only been seen working on Docker Desktop.

## Decision

1. `infra/scripts/setup_secrets.py` writes the directory `infra/secrets/<env>` as mode `0700` and every file as mode `0640`, owned by the user who runs it and that user's primary group. It never overwrites a value. On every run it also sets mode `0640` on the files that already exist, so secrets made at `0600` are repaired.
2. `api` and `migrate` run as uid 10001 and join that group with `group_add: ["${KANAKKU_SECRETS_GID}"]` (`infra/compose/compose.yaml`). `KANAKKU_SECRETS_GID` is in the env file, and its example value is 1000. The owner sets it to `id -g` of the user who ran `make setup-secrets`.
3. `postgres` starts as root. `infra/postgres/entrypoint.sh` copies the secrets into the tmpfs `/run/kanakku-secrets` as root (directory `0700`, files `0400`, owner `postgres`), then runs the image entrypoint, which drops to `postgres`. The script refuses a target that is not a tmpfs, so a secret never lands in the container's writable layer. The compose file adds only the capabilities this needs (`CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `SETGID`, `SETUID`), and `check_compose_policy.py` allows exactly those for `postgres`.
4. `make up` and `make dev` run `infra/scripts/check_secret_access.py` before they start a stack. It applies the native permission rules (owner, then group, then others, with the `group_add` groups) to the real files and the resolved config. It also refuses a secret file with any "others" permission bit, a secrets directory with any group or "others" bit, group 0 on a secret file, and group 0 in the `user` or `group_add` of a service that does not run as root. It stops with the exact fix, for example the value for `KANAKKU_SECRETS_GID`. Because it runs on the host, it gives the same answer on Docker Desktop and on a native engine.

## Consequences

- Only the host user's group can read the files, and only through the containers that list the group. The `0700` directory keeps every other host user out.
- `KANAKKU_SECRETS_GID` is per host. The CI env file must set it to the runner's group (`id -g`). If it is wrong, `make up` stops at the check.
- The check reads `user`, `group_add` and `cap_add` of every service in the resolved config, so a new service is covered. A service with no `user` is treated as root.
- `check_secret_access.py` refuses group 0 on a secret file and in the groups of a non-root service. Setup run as root would put the files in the root group, and then `api` would join it. `make setup-secrets` does not repair this. The check names the fix.
- Tests: `backend/tests/tooling/test_setup_secrets.py` and `test_secret_access.py`.

## Options considered

| Option | Why not |
|--------|---------|
| `uid`, `gid` and `mode` on the compose secret | Compose ignores them for file secrets. |
| `chown` the files to the container uids | It needs root on the host, so the owner could no longer read or rotate the files. The uids differ per service (999 and 10001), so each secret would need its own owner. Docker Desktop's file sharing refuses it. |
| Mode `0644` (world-readable) | It leaves the secrets protected by the directory mode alone. One wrong `chmod`, a copy, or a backup of the directory then exposes them to every local user, and any process in a container that mounts the file can read them. The group route keeps the "others" bits at zero. |
| Run the containers as the host uid | The images use fixed non-root uids with a read-only root, and `postgres` needs its own uid for the data directory. The host uid also differs between machines. |
| Copy the secrets to a tmpfs in every service | It needs a root entrypoint and extra capabilities in `api`, which breaks SR-30. `postgres` starts as root anyway, so only it copies. |
| Environment variables or an env file for secrets | Forbidden by SR-10. |
