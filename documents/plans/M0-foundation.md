# M0 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A clean host runs the core stack (`caddy`, `migrate`, `api`, `postgres`) over HTTPS. The single owner signs in with a password and TOTP. CI enforces every gate that later milestones rely on.

**Architecture:** One Python package (`kanakku`) with `kernel/` (pure rules), `platform/` (shared infrastructure), `modules/identity`, and `entrypoints/`. PostgreSQL enforces owner isolation with forced RLS and least-privilege roles. Reads that happen before a session exists go only through `SECURITY DEFINER` functions. A React web app is built into the Caddy image. Caddy terminates TLS with its internal CA on `kanakku.localhost`.

**Tech Stack:** Python 3.14, uv, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (sync) with psycopg 3, Alembic, argon2-cffi, cryptography, pyotp, pytest, pytest-xdist, ruff, mypy, import-linter, grimp. PostgreSQL 18 with pgvector. React, TypeScript, Vite, TanStack Router (code-based routes), TanStack Query, Zustand, React Hook Form, Zod, Tailwind CSS v4, shadcn/ui, `@hey-api/openapi-ts`, Vitest, React Testing Library, MSW, Playwright, axe-core. Docker Compose, Caddy 2, GitHub Actions.

**Spec:** [documents/DELIVERY.md](../DELIVERY.md), Section 5. It cites [PRD.md](../PRD.md), [ARCHITECTURE.md](../ARCHITECTURE.md), [SECURITY.md](../SECURITY.md), [TEST.md](../TEST.md), [REVIEW.md](../REVIEW.md), and [DESIGN.md](../DESIGN.md). Read DELIVERY Appendix C (calls 7 to 11) before Task 14.

**Build notes.** The build changed a few interfaces, and this plan now shows the built form. Four decisions that came out of M0 are recorded as ADRs: [0002 credential-version guard](../adr/0002-credential-version-guard.md) (Tasks 15, 18, 19, 20), [0003 secret file access on a native Docker Engine](../adr/0003-secret-file-access-on-native-docker.md) (Tasks 8 and 30), [0004 image provenance](../adr/0004-image-provenance.md) (Task 30), and [0005 correlation ID context isolation](../adr/0005-correlation-id-context-isolation.md) (Task 36). The ADR of the CSP and style injection is [0001](../adr/0001-sonner-runtime-style-injection.md).

## Global Constraints

- **Branch.** Work on `m0-foundation`, created from `dev`.
- **Commits.** Use a conventional prefix (`feat`, `fix`, `test`, `chore`, `build`, `ci`, `docs`). Every commit message ends with the trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Each commit that adds a dependency states why (SR-29).
- **Versions.** Use the current stable release of every library. The lockfiles (`backend/uv.lock`, `pnpm-lock.yaml`) pin exact versions with hashes. Pin third-party images by digest (`image@sha256:...`).
- **Python.** Use Python 3.14 and generate IDs with `uuid.uuid7()`. Datetimes are timezone-aware UTC. Never `print` in package code.
- **Database.** One database, `kanakku`. Create these schemas: `identity`, `ledger`, `currency`, `imports`, `planning`, `debt`, `reporting`, `reporting_ai`, `documents`, `ai`, `notify`, `audit`, `ops`.
- **Roles.** No runtime role is a superuser or owns any object.

  | **Role**             | **Attributes**                                   | **statement_timeout** |
  |----------------------|--------------------------------------------------|-----------------------|
  | `kanakku_migrator`   | LOGIN, BYPASSRLS, owns the database and schemas  | none                  |
  | `kanakku_api`        | LOGIN                                            | `5s`                  |
  | `kanakku_ai`         | LOGIN                                            | `3s`                  |
  | `kanakku_indexer`    | LOGIN                                            | `60s`                 |
  | `kanakku_worker`     | LOGIN                                            | `30s`                 |
  | `kanakku_dispatcher` | LOGIN                                            | `5s`                  |
  | `kanakku_backup`     | LOGIN, BYPASSRLS, member of `pg_read_all_data`   | none                  |

- **RLS.** Every owned table uses `ENABLE` and `FORCE ROW LEVEL SECURITY`, with the policy `owner_isolation` set to `USING (<col> = NULLIF(current_setting('app.owner_id', true), '')::uuid) WITH CHECK (<same>)`. `NULLIF` makes an empty setting, which a pooled connection keeps after its transaction, match no row instead of raising a cast error (ARCHITECTURE 7.8). `<col>` is `owner_id`. For `identity.owners` it is `id`.
- **Session cookie.** `__Host-kp_session`, with `Secure`, `HttpOnly`, `SameSite=Lax`, and `Path=/`. The token is `secrets.token_urlsafe(32)`. The database stores only `sha256(token)`.
- **Session timeouts.** 30 minutes idle and 12 hours absolute by default. Set them with `KANAKKU_SESSION_IDLE_MINUTES` and `KANAKKU_SESSION_ABSOLUTE_HOURS`.
- **Step-up.** It lasts 5 minutes. These actions require it: password change, recovery-code regeneration, and TOTP re-enrolment.
- **CSRF and Origin.**
  - The CSRF header is `X-CSRF-Token`. Its value is `base64url(HMAC-SHA256(derive_key(app_key, b"csrf"), session_token))`, without padding.
  - Every unsafe method (anything except GET, HEAD, and OPTIONS) needs an `Origin` header that exactly equals `KANAKKU_PUBLIC_ORIGIN`.
  - Authenticated unsafe requests also need a valid CSRF header.
- **Public routes.** Exactly these: `POST /api/v1/auth/sign-in`, `GET /health/live`, and `GET /health/ready`.
- **Maintenance.** Unsafe requests return `503` with `Retry-After: 60`. The one exception is `POST /api/v1/auth/sign-out`.
- **Credentials.**
  - The login is NFKC-normalised, trimmed, and casefolded, then must match `^[a-z0-9][a-z0-9._-]{2,63}$`.
  - Passwords are 12 to 1,024 characters after NFKC. Hash them with the argon2-cffi defaults.
  - TOTP uses SHA-1, 6 digits, a 30-second step, and one step either side. A step can be used only once.
  - There are 10 recovery codes, each matching `^[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}$`, stored as Argon2id hashes.
  - The issuer is `Kanakkupilla`.
- **Throttle.** Count every failed sign-in or step-up in the last 15 minutes, whatever login was typed. The first 5 have no delay. Failure 6 waits 1 second, and the wait doubles with each further failure, up to 900 seconds.
- **Problem details (AD-18).**
  - Content type is `application/problem+json`.
  - The body keys are a subset of `type`, `title`, `status`, `code`, `detail`, `correlation_id`, and `errors`.
  - `type` is `/problems/<code>`.
  - Status mapping: `ValidationFailed` 422, `IdempotencyKeyReused` 422, `Unauthenticated` 401, `StepUpRequired` 401, `Forbidden` 403, `NotFound` 404, `Conflict` 409, `PreconditionRequired` 428, `RateLimited` 429 (`Retry-After`), `Unavailable` 503 (`Retry-After`), `Unexpected` 500.
  - Every response carries `X-Correlation-ID`.
- **Sign-in failure copy.** Every credential or code failure returns `401`, code `unauthenticated`, with detail `Sign-in failed.`.
- **Caddy headers.** These exact values:
  - `Content-Security-Policy: default-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`
  - `Referrer-Policy: no-referrer`
  - `Permissions-Policy: microphone=(self), camera=(self), geolocation=()`
  - `Strict-Transport-Security: max-age=31536000`
  - `X-Content-Type-Options: nosniff`
- **Logs.**
  - Logs are JSON to stdout, with only these keys: `ts`, `level`, `logger`, `event`, `service`, `correlation_id`, `route`, `method`, `status`, `duration_ms`, `module`, `result`, `error_code`, `session_id`, `exc_type`, and `exc_frames`.
  - Never log bodies, money, payees, document text, prompts, tokens, cookies, or exception messages (SR-20).
- **Secrets.**
  - Secrets load only from `/run/secrets` (SR-10). The file names inside containers are `kanakku_db_password` and `kanakku_app_encryption_key`.
  - The app key file holds lines of the form `<version>:<base64 of 32 bytes>`.
- **Containers.**
  - Containers run as non-root, with `cap_drop: [ALL]` and `security_opt: [no-new-privileges:true]`.
  - Only `caddy` publishes ports, bound to `${KANAKKU_BIND_ADDRESS}` (`127.0.0.1` in Phase 1).
  - The `app` and `data` networks are `internal: true`.
- **Web.**
  - Dark only (DS-01). Colour values appear only in `apps/web/src/shared/ui/theme.css` (DS-02).
  - Features import UI only from `shared/ui/index.ts` (DS-19).
  - No `localStorage`, `sessionStorage`, `indexedDB`, `caches`, or `dangerouslySetInnerHTML` (SR-22, SR-23).
  - TanStack Query is never persisted (FRE-06). There are no optimistic updates (FRE-07).
- **Tests.**
  - Integration tests connect as runtime roles. Only the harness uses the superuser or migrator.
  - No test touches the network beyond the test stack.
  - Security and isolation tests are never skipped.
  - Unit tests may use `tmp_path`, but never a database, network, or model (TEST §2).
- **Commands.** Run Python commands from `backend/` with `uv run`. Run web commands with `pnpm --filter web ...` from the repository root.

## Review Focus

These inputs and failure modes follow from the spec, but no feature test exercises them directly. Each line names the test that pins it, in the task that owns it.

1. **Ignored files.** The inherited `.gitignore` patterns `env/` and `lib/` silently drop `infra/compose/env/*.example` and `apps/web/src/lib/*`. **Test:** Task 1, `check-gitignore`.
2. **Login and password forms.**
   - A login typed with different case, spaces, or full-width characters must reach the same account.
   - A password with a ligature or composed accent must verify however it was typed.
   - A 1,025-character password must be rejected before Argon2 runs.
   **Tests:** Task 14 `test_normalize_login_*` and `test_password_nfkc_*`, and Task 18 `test_sign_in_rejects_oversized_password_with_422`.
3. **Origin variants on unsafe requests.** A missing `Origin`, `Origin: null`, a look-alike host (`https://kanakku.localhost.evil.com`), and a scheme mismatch (`http://`) must all be rejected. A spoofed `X-Request-ID` containing a newline must be replaced. **Tests:** Task 17 `test_gate_rejects_origin_variants`, and Task 4 `test_correlation_rejects_malformed_request_id`.
4. **Laptop sleep.** After a wall-clock jump past the idle timeout, the old session cookie must fail, even though no request came in between. **Test:** Task 17 `test_gate_rejects_session_after_idle_gap`.
5. **Sign-out in one tab while another tab is open.** The other tab must drop private state without a reload. **Tests:** Task 26 `listenForSignOut` tests, and Task 32 `sign-out in one tab clears the other`.

---

### Task 1: Repository layout and hygiene

**Files:**
- Modify: `.gitignore`
- Create: `Makefile`, `package.json`, `pnpm-workspace.yaml`, `.node-version`, `.editorconfig`, `infra/scripts/check-gitignore.sh`, `documents/adr/README.md`, `documents/runbooks/README.md`
- Modify: `README.md` (stub, filled in Task 33)

**Interfaces:**
- Produces: the `make help` and `make check-gitignore` targets. Later tasks add targets to the same `Makefile`.

- [ ] **Step 1: Write the failing check.** `infra/scripts/check-gitignore.sh` (bash, `set -euo pipefail`). It asserts that `git check-ignore -q --no-index <path>` exits **1** (not ignored) for:
  - `infra/compose/env/prod.env.example`
  - `apps/web/src/lib/utils.ts`
  - `backend/src/kanakku/platform/web/app.py`
  - `packages/api-client/src/generated/index.ts`

  It also asserts the command exits **0** (ignored) for:
  - `infra/secrets/prod/kanakku_db_password`
  - `infra/compose/env/prod.env`
  - `apps/web/node_modules/x`
  - `backend/.venv/x`
  - `apps/web/dist/index.html`
  - `apps/web/playwright-report/index.html`

  On failure it prints each wrong path.
- [ ] **Step 2: Run it to see it fail.** Run `bash infra/scripts/check-gitignore.sh`. Expected: FAIL for `infra/compose/env/prod.env.example` and `apps/web/src/lib/utils.ts`.
- [ ] **Step 3: Fix `.gitignore`.**
  - Anchor the Python-template patterns that collide: `env/` becomes `/env/`, `lib/` becomes `/lib/`, and `lib64/` becomes `/lib64/`.
  - Append: `infra/secrets/`, `infra/compose/env/*.env`, `node_modules/`, `apps/web/dist/`, `apps/web/playwright-report/`, `apps/web/test-results/`, and `.pnpm-store/`.
- [ ] **Step 4: Add the workspace files.**
  - Root `package.json`: private, with `packageManager` set to the current pnpm.
  - `pnpm-workspace.yaml`: `apps/web` and `packages/*`.
  - `.node-version`: the current Node LTS.
  - `Makefile`: `SHELL := bash`, a `help` target that lists targets with `##` comments, and `check-gitignore`.
  - `documents/adr/README.md` and `documents/runbooks/README.md`: one line each on what the folder holds.
- [ ] **Step 5: Run it to see it pass.** Run `make check-gitignore`. Expected: exit 0.
- [ ] **Step 6: Commit.**

```bash
git add .gitignore Makefile package.json pnpm-workspace.yaml .node-version .editorconfig infra/scripts/check-gitignore.sh documents/adr/README.md documents/runbooks/README.md README.md
git commit -m "chore: set up repository layout and fix ignore patterns"
```

### Task 2: Backend package and Python toolchain

**Files:**
- Create: `backend/pyproject.toml`, `backend/uv.lock`, `backend/.python-version`
- Create: `backend/src/kanakku/__init__.py`, plus empty `__init__.py` files in `kernel/`, `platform/`, `modules/`, and `entrypoints/`
- Create: `backend/tests/__init__.py`, `backend/tests/architecture/boundaries.py`, `backend/tests/architecture/test_boundaries.py`
- Modify: `Makefile` (add the `lint`, `typecheck`, `boundaries`, and `test-unit` targets)

**Interfaces:**
- Produces: `find_cross_module_violations(graph: grimp.ImportGraph, *, modules_root: str = "kanakku.modules") -> list[str]`. It returns `"<importer> -> <imported>"` for every import from `kanakku.modules.A.*` into `kanakku.modules.B.*`, where B is not A, unless the imported module starts with `kanakku.modules.B.public`.

- [ ] **Step 1: Write the failing test.** Build synthetic graphs with `grimp.ImportGraph()`, `add_module`, and `add_import`.

```python
def test_cross_module_import_outside_public_is_reported():
    g = grimp.ImportGraph()
    for m in ["kanakku.modules.ledger.commands", "kanakku.modules.identity.repository",
              "kanakku.modules.identity.public.queries"]:
        g.add_module(m)
    g.add_import(importer="kanakku.modules.ledger.commands", imported="kanakku.modules.identity.repository")
    g.add_import(importer="kanakku.modules.ledger.commands", imported="kanakku.modules.identity.public.queries")
    assert find_cross_module_violations(g) == [
        "kanakku.modules.ledger.commands -> kanakku.modules.identity.repository"]

def test_real_package_has_no_cross_module_violations():
    assert find_cross_module_violations(grimp.build_graph("kanakku")) == []
```

- [ ] **Step 2: Run the test to see it fail.** Run `cd backend && uv run pytest tests/architecture -v`. Expected: FAIL (`ImportError` for `find_cross_module_violations`).
- [ ] **Step 3: Set up `backend/pyproject.toml` and the boundary helper.**
  - `pyproject.toml`:
    - `[project]` named `kanakku`, `requires-python = ">=3.14"`. Base dependencies: `pydantic`, `pydantic-settings`, `sqlalchemy`, `psycopg[binary]`, and `alembic`.
    - Optional extras: `api` (`fastapi`, `uvicorn[standard]`, `argon2-cffi`, `cryptography`, `pyotp`), plus empty `ai`, `worker`, `documents`, and `backup` extras.
    - Dev group: `pytest`, `pytest-xdist`, `filelock`, `ruff`, `mypy`, `import-linter`, `grimp`, `bandit`, `pip-audit`, `pip-licenses`, `schemathesis`, and `httpx2`. Starlette's `TestClient` needs `httpx2`, and it warns when only `httpx` is installed.
    - `[project.scripts] kanakku-cli = "kanakku.entrypoints.cli:main"`.
  - Tool configuration:
    - ruff rule sets E, F, I, B, UP, S, SIM, RUF, DTZ, T20, BLE, and PL. Per-file ignore of `S101` under `tests/`.
    - `mypy` with `strict = true` and `plugins = ["pydantic.mypy"]`.
    - pytest with `addopts = "--strict-markers -ra"` and `testpaths = ["tests"]`.
  - `[tool.importlinter]` with `root_package = "kanakku"` and `include_external_packages = true`. Contracts:
    1. `forbidden`: `kanakku.kernel` must not import `kanakku.platform`, `kanakku.modules`, `kanakku.entrypoints`, `sqlalchemy`, `psycopg`, `fastapi`, `starlette`, `httpx`, or `alembic`.
    2. `forbidden`: `kanakku.platform` must not import `kanakku.modules` or `kanakku.entrypoints`.
    3. `layers` for `kanakku.modules.identity`: (`router` | `public.commands` | `public.queries`) above (`commands` | `queries` | `tasks`) above (`domain` | `repository`) above `models`. Every layer is in parentheses, so a layer that does not exist yet is optional.
    4. `forbidden` (SR-18): `kanakku` must not import `httpx`, `httpx2`, or `requests`. M3 narrows this to allow `kanakku.platform.http`. grimp reduces an external import to its top-level package, so `urllib.request`, `http.client`, and `aiohttp` are checked by an AST scan in `tests/architecture/test_outbound_http.py` instead.
    5. `forbidden` (ARCHITECTURE 6.2, added in Task 14): the `domain` package of every module must not import `kanakku.platform`, `kanakku.entrypoints`, `sqlalchemy`, `psycopg`, `fastapi`, `starlette`, `httpx`, `httpx2`, `requests`, `alembic`, or `celery`.
  - Implement `boundaries.py` by walking `graph.modules`.
- [ ] **Step 4: Run the test to see it pass.** Run `cd backend && uv run pytest tests/architecture -v`. Expected: PASS.
- [ ] **Step 5: Add Makefile targets and verify.**
  - `lint`: `ruff check` and `ruff format --check`.
  - `typecheck`: `mypy src tests`.
  - `boundaries`: `lint-imports` and `pytest tests/architecture`.
  - `test-unit`: `pytest tests/unit tests/tooling -n auto`. Exit code 5 counts as a pass until tests exist.

  Run `make lint typecheck boundaries`. Expected: all pass.
- [ ] **Step 6: Commit.**

```bash
git add backend Makefile
git commit -m "build(backend): add kanakku package, toolchain, and boundary contracts"
```

### Task 3: Kernel errors, IDs, and clock

**Files:**
- Create: `backend/src/kanakku/kernel/errors.py`, `kernel/ids.py`, `kernel/clock.py`
- Test: `backend/tests/unit/kernel/test_errors.py`, `test_ids.py`, `test_clock.py`

**Interfaces:**
- Produces:
  - `FieldError(loc: tuple[str | int, ...], code: str, message: str)`, a frozen dataclass.
  - `KanakkuError(Exception)` with `__init__(self, detail: str | None = None, *, code: str | None = None, errors: Sequence[FieldError] = (), retry_after: int | None = None)`. Its attributes are `code` (the instance code, or the class `default_code`), `detail`, `errors: tuple[FieldError, ...]`, and `retry_after`.
  - Subclasses and their `default_code`:
    - `ValidationFailed`: `validation_failed`
    - `IdempotencyKeyReused`: `idempotency_key_reused`
    - `Unauthenticated`: `unauthenticated`
    - `StepUpRequired`: `step_up_required`
    - `Forbidden`: `forbidden`
    - `NotFound`: `not_found`
    - `Conflict`: `conflict`
    - `PreconditionRequired`: `precondition_required`
    - `RateLimited`: `rate_limited`, which requires `retry_after`
    - `Unavailable`: `unavailable`
    - `Unexpected`: `unexpected`
  - `new_id() -> uuid.UUID`, which is UUIDv7.
  - `Clock(Protocol)` with `now() -> datetime`, plus `SystemClock` and `FixedClock(at: datetime)` with `advance(delta: timedelta) -> None`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_error_uses_default_code_and_allows_override():
    assert NotFound().code == "not_found"
    assert Conflict("stale", code="reconciled_period").code == "reconciled_period"

def test_rate_limited_requires_retry_after():
    with pytest.raises(ValueError):
        RateLimited()
    assert RateLimited(retry_after=3).retry_after == 3

def test_new_id_is_uuid7_and_time_ordered():
    ids = [new_id() for _ in range(1000)]
    assert all(i.version == 7 for i in ids)
    assert ids == sorted(ids)

def test_fixed_clock_rejects_naive_and_advances():
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 12, 10, 10, 0))
    c = FixedClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC))
    c.advance(timedelta(minutes=31))
    assert c.now() == datetime(2026, 12, 10, 10, 31, tzinfo=UTC)
```

- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/kernel -v`. Expected: FAIL (`ImportError`).
- [ ] **Step 3: Implement the three modules** with the signatures above. `new_id` returns `uuid.uuid7()`. `SystemClock.now` returns `datetime.now(UTC)`.
- [ ] **Step 4: Run the tests to see them pass.** Run `cd backend && uv run pytest tests/unit/kernel -v`. Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/kernel backend/tests/unit/kernel
git commit -m "feat(kernel): add typed errors, UUIDv7 ids, and injectable clock"
```

### Task 4: Redaction, structured logging, and correlation IDs

**Files:**
- Create: `backend/src/kanakku/kernel/redaction.py`
- Create: `backend/src/kanakku/platform/telemetry/__init__.py`, `logging.py`, `correlation.py`
- Test: `backend/tests/unit/kernel/test_redaction.py`, `tests/unit/platform/test_logging.py`, `tests/unit/platform/test_correlation.py`

**Interfaces:**
- Produces:
  - `SAFE_LOG_FIELDS: Final[frozenset[str]]`, the log keys from Global Constraints minus `ts`, `level`, `logger`, `event`, `exc_type`, and `exc_frames`.
  - `redact_mapping(data: Mapping[str, object], allowed: frozenset[str]) -> dict[str, object]`.
  - `SafeJsonFormatter(logging.Formatter)` and `configure_logging(*, service: str, level: str = "INFO") -> None`.
  - `correlation_id_var: ContextVar[str | None]` and `current_correlation_id() -> str`, which generates and stores an ID when none is set.
  - `CorrelationMiddleware` (ASGI). It reads `X-Request-ID` only if the value matches `^[0-9a-fA-F-]{36}$`, otherwise it generates `str(new_id())`. It sets the context variable and adds the response header `X-Correlation-ID`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_log_drops_unknown_fields(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("auth.signin", extra={"payee": "ACME", "amount": "10.00", "result": "failure"})
    line = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert line["event"] == "auth.signin" and line["result"] == "failure"
    assert "payee" not in line and "amount" not in line

def test_log_with_args_does_not_interpolate(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("signin failed for %s", "alice")
    out = capsys.readouterr().out
    assert "alice" not in out and "signin failed for %s" in out

def test_exception_logs_type_and_frames_not_message(capsys):
    configure_logging(service="api")
    try:
        raise ValueError("amount 10.00 for payee ACME")
    except ValueError:
        logging.getLogger("t").exception("unexpected_error")
    line = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert line["exc_type"] == "ValueError" and "10.00" not in json.dumps(line)

def test_correlation_rejects_malformed_request_id():
    client = TestClient(app_with_middleware())
    r = client.get("/echo", headers={"X-Request-ID": "abc\r\nInjected: 1"})
    assert re.fullmatch(r"[0-9a-f-]{36}", r.headers["X-Correlation-ID"])

def test_correlation_keeps_valid_request_id():
    rid = "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"
    r = TestClient(app_with_middleware()).get("/echo", headers={"X-Request-ID": rid})
    assert r.headers["X-Correlation-ID"] == rid and r.json()["cid"] == rid
```

  `app_with_middleware()` is a test helper: a Starlette app with `CorrelationMiddleware` and `/echo` returning `{"cid": current_correlation_id()}`.
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/kernel/test_redaction.py tests/unit/platform -v`. Expected: FAIL (`ImportError`).
- [ ] **Step 3: Implement.** The formatter builds the output from these parts:
  - `ts`, `level`, `logger`, and `service`.
  - `event`, which is `record.msg` when it is a `str` (never `record.getMessage()`).
  - The allowlisted extras.
  - `correlation_id` from the context variable.
  - For exceptions, `exc_type` and `exc_frames` as a list of `"file:line:function"` built with `traceback.extract_tb`.
- [ ] **Step 4: Run the tests to see them pass.** Run the same command. Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/kernel/redaction.py backend/src/kanakku/platform/telemetry backend/tests/unit
git commit -m "feat(platform): add allowlisted JSON logging and correlation ids"
```

### Task 5: Settings and secrets

**Files:**
- Create: `backend/src/kanakku/platform/config.py`
- Test: `backend/tests/unit/platform/test_config.py`

**Interfaces:**
- Produces: `Settings(BaseSettings)`, frozen, with `env_prefix="KANAKKU_"` and `secrets_dir="/run/secrets"`. Fields:
  - `environment: Literal["dev", "test", "prod"]`
  - `public_origin: str`: must be `https://host[:port]` with no path
  - `db_host: str`, `db_port: int = 5432`, `db_name: str = "kanakku"`, `db_user: str`
  - `db_password: SecretStr`
  - `app_encryption_key: SecretStr | None = None`
  - `session_idle_minutes: int = 30` (5 to 1,440)
  - `session_absolute_hours: int = 12` (1 to 168)
  - `statement_timeout_ms: int = 5000`
  - `alembic_dir: Path = Path("/app/alembic")`
- Also produces:
  - `SECRET_FIELDS = frozenset({"db_password", "app_encryption_key"})`
  - `class ConfigError(Exception)`
  - `load_settings(*, secrets_dir: Path | None = None, environ: Mapping[str, str] | None = None) -> Settings`
  - `database_url(settings: Settings) -> sqlalchemy.engine.URL`, using the `postgresql+psycopg` driver

- [ ] **Step 1: Write the failing tests.** They use `tmp_path` as the secrets directory and an explicit `environ` dict.

```python
def test_loads_password_from_secret_file(tmp_path):
    (tmp_path / "kanakku_db_password").write_text("s3cret")
    s = load_settings(secrets_dir=tmp_path, environ=BASE_ENV)
    assert s.db_password.get_secret_value() == "s3cret"
    assert "s3cret" not in repr(s)

def test_secret_in_environment_is_refused(tmp_path):
    with pytest.raises(ConfigError, match="KANAKKU_DB_PASSWORD"):
        load_settings(secrets_dir=tmp_path, environ={**BASE_ENV, "KANAKKU_DB_PASSWORD": "x"})

def test_public_origin_must_be_https_origin_without_path(tmp_path):
    (tmp_path / "kanakku_db_password").write_text("x")
    with pytest.raises(ValidationError):
        load_settings(secrets_dir=tmp_path, environ={**BASE_ENV, "KANAKKU_PUBLIC_ORIGIN": "https://kanakku.localhost/app"})
```

  `BASE_ENV` holds `KANAKKU_ENVIRONMENT=test`, `KANAKKU_PUBLIC_ORIGIN=https://kanakku.localhost`, `KANAKKU_DB_HOST=db`, and `KANAKKU_DB_USER=kanakku_api`.
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/platform/test_config.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** `load_settings` refuses any `KANAKKU_<FIELD>` environment variable for a field in `SECRET_FIELDS`. It then builds `Settings` with `_secrets_dir` and the given environment.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/platform/config.py backend/tests/unit/platform/test_config.py
git commit -m "feat(platform): add settings that read secrets only from /run/secrets"
```

### Task 6: App factory, problem details, and liveness

**Files:**
- Create: `backend/src/kanakku/platform/web/__init__.py`, `app.py`, `problems.py`, `health.py`
- Test: `backend/tests/unit/platform/test_problems.py`, `test_app.py`

**Interfaces:**
- Consumes: Task 3 errors, and Task 4 `CorrelationMiddleware` and `current_correlation_id`.
- Produces:
  - `STATUS_BY_ERROR: Mapping[type[KanakkuError], int]`, as in Global Constraints.
  - `problem_response(error: KanakkuError) -> JSONResponse`.
  - `install_problem_handlers(app: FastAPI) -> None`, which handles:
    - `KanakkuError`
    - `RequestValidationError`, mapped to `ValidationFailed` with `errors[]` of `{loc, code, message}`, never the submitted input
    - `StarletteHTTPException` 404 to `NotFound`, and 405 to a status 405 problem with code `method_not_allowed`
    - `Exception`, mapped to `Unexpected` and logged with the event `unexpected_error`
  - `PROBLEM_RESPONSES: dict[int | str, dict[str, Any]]`, documenting `application/problem+json` for the 401, 403, 404, 409, 422, 428, 429, and 503 statuses in OpenAPI.
  - `create_app(*, service: str, routers: Sequence[APIRouter], dependencies: Sequence[params.Depends] = ()) -> FastAPI`. It sets `docs_url=None`, `redoc_url=None`, and `openapi_url=None`, adds `CorrelationMiddleware`, installs the handlers, and includes `live_router` and the given routers.
  - `live_router`: `GET /health/live` returns `200 {"status": "live"}`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_every_error_type_has_a_status():
    def all_subclasses(c): return set(c.__subclasses__()).union(*(all_subclasses(s) for s in c.__subclasses__()))
    assert all_subclasses(KanakkuError) <= set(STATUS_BY_ERROR)

def test_not_found_is_problem_json_with_correlation_id(client):
    r = client.get("/raise/not-found")
    assert r.status_code == 404 and r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["code"] == "not_found" and body["type"] == "/problems/not_found"
    assert body["correlation_id"] == r.headers["X-Correlation-ID"]

def test_validation_error_does_not_echo_input(client):
    r = client.post("/typed", json={"count": "secret-value"})
    assert r.status_code == 422 and "secret-value" not in r.text
    assert r.json()["errors"][0]["loc"] == ["body", "count"]

def test_unexpected_error_is_generic(client):
    r = client.get("/raise/boom")
    assert r.status_code == 500
    assert set(r.json()) <= {"type", "title", "status", "code", "detail", "correlation_id", "errors"}
    assert "Traceback" not in r.text and "boom" not in r.text

def test_rate_limited_sets_retry_after(client):
    assert client.get("/raise/rate").headers["Retry-After"] == "7"
```

  The `client` fixture builds `create_app` with a test router that raises each error, and uses `TestClient(..., raise_server_exceptions=False)`.
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/platform/test_problems.py tests/unit/platform/test_app.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above. The title for each type is a short fixed English phrase. `detail` comes from the error, and is never set for `Unexpected`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/platform/web backend/tests/unit/platform
git commit -m "feat(platform): add app factory with RFC 9457 problem details"
```

### Task 7: Key derivation and sealing

**Files:**
- Create: `backend/src/kanakku/platform/security/__init__.py`, `crypto.py`
- Test: `backend/tests/unit/platform/test_crypto.py`

**Interfaces:**
- Produces:
  - `class DecryptionFailed(Exception)`
  - `parse_key_ring(text: str) -> tuple[dict[int, bytes], int]`. Each line is `<version>:<base64>`, and each key must be 32 bytes. The current version is the highest.
  - `derive_key(master: bytes, purpose: bytes) -> bytes`: HKDF-SHA256 with a 32-byte length and `info=b"kanakku/" + purpose`.
  - `Sealer(keys: Mapping[int, bytes], current_version: int)` with these methods:
    - `seal(plaintext: bytes, *, aad: bytes) -> bytes`: a 1-byte version, a 12-byte random nonce, then the AES-GCM ciphertext and tag.
    - `open(blob: bytes, *, aad: bytes) -> bytes`
    - `master_key() -> bytes`: the current key, used as the input to `derive_key`.
  - `sealer_from_secret(secret: SecretStr) -> Sealer`

- [ ] **Step 1: Write the failing tests.**

```python
def test_seal_roundtrip_and_nonce_uniqueness(): ...  # open(seal(b"x", aad=A), aad=A) == b"x"; two seals differ
def test_wrong_aad_fails():  # aad=b"owner-a/totp" vs b"owner-b/totp" raises DecryptionFailed
def test_tampered_blob_fails():  # flip last byte -> DecryptionFailed
def test_old_version_still_opens_after_rotation():  # sealed with ring {1}, opened with ring {1,2} current 2
def test_unknown_version_fails():
def test_parse_key_ring_rejects_short_key():  # "1:" + b64(16 bytes) -> ValueError
def test_derive_key_is_deterministic_and_purpose_separated():
    assert derive_key(M, b"csrf") == derive_key(M, b"csrf") != derive_key(M, b"other")
```

- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/platform/test_crypto.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** with `cryptography.hazmat.primitives.ciphers.aead.AESGCM` and `cryptography.hazmat.primitives.kdf.hkdf.HKDF`. Get nonces from `os.urandom(12)`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/platform/security backend/tests/unit/platform/test_crypto.py
git commit -m "feat(platform): add AES-GCM sealing with versioned keys and HKDF"
```

### Task 8: PostgreSQL init, secrets script, and test stack

**Files:**
- Create: `infra/scripts/setup_secrets.py`, `infra/postgres/init/10-roles.sh`, `infra/compose/compose.test.yaml`
- Test: `backend/tests/tooling/test_setup_secrets.py`
- Modify: `Makefile` (add `setup-secrets ENV=<dev|test|prod>`, `test-stack-up`, and `test-stack-down`)

**Interfaces:**
- Produces:
  - `python3 infra/scripts/setup_secrets.py --env {dev,test,prod} [--root infra/secrets]`. It writes `<root>/<env>/` (mode 0700) with mode-0640 files (Task 30 changed this from 0600; see ADR 0003):
    - `pg_superuser_password`
    - `pg_kanakku_migrator_password`, `pg_kanakku_api_password`, `pg_kanakku_ai_password`, `pg_kanakku_indexer_password`, `pg_kanakku_worker_password`, `pg_kanakku_dispatcher_password`, `pg_kanakku_backup_password`
    - `app_encryption_key`

    It never overwrites a value, sets mode 0640 on files that already exist, and prints only the names it created. Passwords come from `secrets.token_urlsafe(32)`. The key is `"1:" + base64(os.urandom(32))`.
  - The test stack, Compose project `kanakku-test`, with PostgreSQL on `127.0.0.1:${KANAKKU_TEST_PG_PORT:-55432}`.

- [ ] **Step 1: Write the failing tests** (tooling tests use `tmp_path` and run `main([...])` in-process):
  - `test_creates_all_files_with_mode_0640`
  - `test_second_run_does_not_overwrite`: compare contents before and after.
  - `test_key_file_parses_as_key_ring`: `parse_key_ring` from Task 7 returns version 1.
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/tooling/test_setup_secrets.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement the script and the init script.**
  - `setup_secrets.py`: standard library only.
  - `10-roles.sh`: bash with `set -euo pipefail`. Run every statement through `psql -v ON_ERROR_STOP=1`, passing passwords as psql variables quoted `:'var'`, never as interpolated strings. It does the following, in order:
    1. `CREATE EXTENSION IF NOT EXISTS vector` in `template1`.
    2. Create each role with the attributes and statement timeouts in Global Constraints.
    3. `GRANT pg_read_all_data TO kanakku_backup`.
    4. `CREATE DATABASE kanakku OWNER kanakku_migrator`.
    5. `REVOKE ALL ON DATABASE kanakku FROM PUBLIC`.
    6. `GRANT CONNECT ON DATABASE kanakku` to every role.
    7. In `kanakku`, `REVOKE ALL ON SCHEMA public FROM PUBLIC`, then `GRANT USAGE ON SCHEMA public` to the runtime roles.
  - `compose.test.yaml`:
    - Image `pgvector/pgvector:pg18@sha256:<digest>`.
    - `POSTGRES_PASSWORD_FILE=/run/secrets/pg_superuser_password`.
    - Secrets from `../secrets/test/`.
    - `./../postgres/init` mounted at `/docker-entrypoint-initdb.d`.
    - `tmpfs: /var/lib/postgresql`.
    - A `pg_isready` health check.
    - Command `postgres -c shared_buffers=256MB -c max_connections=100`.
- [ ] **Step 4: Run the tests and the stack.**
  1. Run `cd backend && uv run pytest tests/tooling -v`. Expected: PASS.
  2. Run `make setup-secrets ENV=test && make test-stack-up`.
  3. Run `docker compose -p kanakku-test exec postgres psql -U postgres -d kanakku -Atc "select rolname, rolsuper, rolbypassrls from pg_roles where rolname like 'kanakku_%' order by 1"`.

  Expected: seven rows. `rolsuper` is false everywhere. `rolbypassrls` is true only for `kanakku_backup` and `kanakku_migrator`.
- [ ] **Step 5: Commit.**

```bash
git add infra/scripts/setup_secrets.py infra/postgres infra/compose/compose.test.yaml backend/tests/tooling Makefile
git commit -m "build(infra): add role init, secrets generator, and test database stack"
```

### Task 9: Alembic baseline and integration harness

**Files:**
- Create: `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/0001_baseline.py`
- Create: `backend/src/kanakku/platform/db/__init__.py`, `engine.py`
- Create: `backend/tests/integration/__init__.py`, `backend/tests/integration/conftest.py`
- Test: `backend/tests/integration/db/test_baseline.py`
- Modify: `Makefile` (add `test-int`)

**Interfaces:**
- Produces:
  - `SCHEMAS: Final[tuple[str, ...]]`: the 13 schemas.
  - `RUNTIME_ROLES: Final[tuple[str, ...]] = ("kanakku_api", "kanakku_ai", "kanakku_indexer", "kanakku_worker", "kanakku_dispatcher")`.
  - `create_db_engine(url: URL, *, pool_size: int, application_name: str) -> Engine`, with `pool_pre_ping=True`.
  - Alembic `env.py` uses `config.attributes["url"]` when it is given (tests), otherwise `database_url(load_settings())`. It sets `transaction_per_migration=True`.
  - Fixtures:
    - `pg_admin_url` (session): the superuser URL from `infra/secrets/test`.
    - `worker_db` (session): the name of a per-xdist-worker database cloned from `kanakku_template`.
    - `engine_for` (session): `Callable[[str], Engine]` that returns a cached engine per role.
    - `migrator_engine`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_all_module_schemas_exist(migrator_engine):
    with migrator_engine.connect() as c:
        names = set(c.scalars(text("select schema_name from information_schema.schemata")))
    assert set(SCHEMAS) <= names

def test_runtime_role_reads_alembic_version(engine_for):
    with engine_for("kanakku_api").connect() as c:
        assert c.scalar(text("select version_num from public.alembic_version")) is not None

def test_maintenance_row_exists_and_is_off(engine_for):
    with engine_for("kanakku_api").connect() as c:
        assert c.execute(text("select enabled from ops.maintenance")).all() == [(False,)]
```

- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL (missing fixtures or migration).
- [ ] **Step 3: Implement.**
  - Migration `0001` (revision id `"0001"`):
    - Create the 13 schemas, then `REVOKE ALL ON SCHEMA <s> FROM PUBLIC` for each.
    - `GRANT USAGE ON SCHEMA identity, audit, ops TO kanakku_api`.
    - `GRANT USAGE ON SCHEMA ops TO kanakku_dispatcher, kanakku_worker, kanakku_indexer`.
    - Create `ops.maintenance (singleton boolean primary key default true check (singleton), enabled boolean not null default false, reason text, changed_at timestamptz not null default now())`, insert one row, and `GRANT SELECT` on it to all runtime roles.
    - `GRANT SELECT ON public.alembic_version` to all runtime roles.
  - Harness:
    - Under a `FileLock` in `tmp_path_factory.getbasetemp().parent`, the first worker drops and recreates `kanakku_template` (owner `kanakku_migrator`) and runs `alembic upgrade head` into it as the migrator.
    - Each worker then runs `DROP DATABASE IF EXISTS kanakku_test_<worker>` and `CREATE DATABASE kanakku_test_<worker> TEMPLATE kanakku_template`.
    - `engine_for` reads `infra/secrets/test/pg_<role>_password`.
  - `make test-int` runs, in order:
    1. `setup-secrets ENV=test`
    2. `test-stack-up` (`up -d --wait`)
    3. `pytest tests/integration -n auto`
    4. `test-stack-down` (`down -v`), always
    5. exit with the pytest status
- [ ] **Step 4: Run the tests to see them pass.** Run `make test-int`. Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/alembic.ini backend/alembic backend/src/kanakku/platform/db backend/tests/integration Makefile
git commit -m "feat(db): add Alembic baseline with schemas and per-worker test databases"
```

### Task 10: RLS helper and database guard tests

**Files:**
- Create: `backend/src/kanakku/platform/db/migration_helpers.py`
- Create: `backend/tests/integration/db/guards.py`, `backend/tests/integration/db/privileges.py`
- Test: `backend/tests/unit/platform/test_migration_helpers.py`, `backend/tests/integration/db/test_guards.py`, `test_privileges.py`

**Interfaces:**
- Produces:
  - `owner_rls_statements(table: str, *, owner_column: Literal["owner_id", "id"] = "owner_id") -> list[str]`. It raises `ValueError` unless the table matches `^[a-z_]+\.[a-z_]+$`.
  - `apply_owner_rls(op: alembic.operations.Operations, table: str, *, owner_column: Literal["owner_id", "id"] = "owner_id") -> None`.
  - `OWNER_POLICY: Final = "owner_isolation"`.
  - `NON_OWNED_TABLES: Final[frozenset[str]] = frozenset({"ops.maintenance"})`.
  - In `guards.py`:
    - `find_tables_without_forced_rls(conn: Connection) -> list[str]`
    - `find_dangerous_role_attributes(conn) -> list[str]`
    - `find_objects_owned_by_runtime_roles(conn) -> list[str]`
    - `find_unsafe_definer_functions(conn) -> list[str]`: flags any `SECURITY DEFINER` function in the app schemas that is not owned by `kanakku_migrator`, lacks `search_path` in `proconfig`, or is executable by `PUBLIC`.
  - In `privileges.py`: `EXPECTED_PRIVILEGES: list[tuple[str, str, str, bool]]`, holding (role, table, privilege, allowed).

- [ ] **Step 1: Write the failing tests.**

```python
def test_owner_rls_statements_force_rls_and_policy():
    sql = owner_rls_statements("ops.rls_probe")
    assert sql[1] == "ALTER TABLE ops.rls_probe FORCE ROW LEVEL SECURITY"
    assert "owner_id = NULLIF(current_setting('app.owner_id', true), '')::uuid" in sql[2]

def test_owner_rls_statements_reject_bad_identifier():
    with pytest.raises(ValueError):
        owner_rls_statements("ops.probe; drop table x")

def test_guard_reports_table_without_forced_rls(migrator_engine):
    with migrator_engine.connect() as c:
        c.execute(text("create table ledger.guard_probe (owner_id uuid)"))
        assert "ledger.guard_probe" in find_tables_without_forced_rls(c)
        c.rollback()

def test_schema_has_no_table_without_forced_rls(migrator_engine): ...   # == []
def test_runtime_roles_have_no_dangerous_attributes(migrator_engine): ...  # == []
def test_runtime_roles_own_no_objects(migrator_engine): ...  # == []
def test_guard_reports_definer_function_without_search_path(migrator_engine): ...  # probe function, then rollback
def test_schema_has_no_unsafe_definer_functions(migrator_engine): ...  # == []

@pytest.mark.parametrize(("role", "table", "privilege", "allowed"), EXPECTED_PRIVILEGES)
def test_privilege_matrix(migrator_engine, role, table, privilege, allowed):
    with migrator_engine.connect() as c:
        assert c.scalar(text("select has_table_privilege(:r, :t, :p)"), {"r": role, "t": table, "p": privilege}) is allowed
```

  Starting `EXPECTED_PRIVILEGES`: `("kanakku_api", "ops.maintenance", "SELECT", True)`, `("kanakku_api", "ops.maintenance", "UPDATE", False)`, and `("kanakku_ai", "ops.maintenance", "UPDATE", False)`.
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/platform/test_migration_helpers.py -v && make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement** the helper and the guard queries over `pg_class`, `pg_namespace`, `pg_policy`, `pg_roles`, and `pg_proc`, limited to `SCHEMAS`. `find_tables_without_forced_rls` skips `NON_OWNED_TABLES`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/platform/db/migration_helpers.py backend/tests
git commit -m "test(db): add RLS helper and guards for forced RLS, roles, and definer functions"
```

### Task 11: Principal and unit of work

**Files:**
- Create: `backend/src/kanakku/platform/security/principal.py`, `backend/src/kanakku/platform/db/uow.py`
- Create: `backend/tests/factories/__init__.py`, `backend/tests/factories/principals.py`
- Test: `backend/tests/unit/platform/test_principal.py`, `backend/tests/integration/db/test_uow.py`, `backend/tests/architecture/test_principal_minting.py`

**Interfaces:**
- Produces:
  - `Principal`, an immutable class with slots `owner_id: UUID`, `session_id: UUID | None`, and `kind: Literal["session", "job"]`.
    - `__init__(self, *, owner_id, session_id, kind, _mint: object)` raises `TypeError` unless `_mint` is the module-private sentinel.
    - `@classmethod _from_session(cls, *, owner_id: UUID, session_id: UUID) -> Principal`. Only `platform/security/session.py` (Task 17) and `tests/factories` may call it. `for_job` arrives in M2.
  - `UnitOfWork(engine: Engine, principal: Principal | None, *, statement_timeout_ms: int)`:
    - On enter, it opens a `Session`, then runs `SELECT set_config('statement_timeout', :ms, true)` and, with a principal, `SELECT set_config('app.owner_id', :owner, true)`, both with bound parameters.
    - It has a `session` property, a `principal` attribute, and `commit()`. Exit rolls back unless `commit()` ran.
  - `UowFactory = Callable[[Principal | None], UnitOfWork]` and `make_uow_factory(engine: Engine, *, statement_timeout_ms: int) -> UowFactory`.
  - `principal_for_tests(owner_id: UUID, session_id: UUID | None = None) -> Principal` in `tests/factories/principals.py`.
  - The fixture `api_uow` in `tests/integration/conftest.py`: `Callable[[Principal | None], UnitOfWork]` on the `kanakku_api` engine, with `statement_timeout_ms=5000`. Later tasks reuse it.

- [ ] **Step 1: Write the failing tests.**

```python
def test_principal_cannot_be_built_directly():
    with pytest.raises(TypeError):
        Principal(owner_id=uuid7(), session_id=None, kind="session", _mint=object())

def test_principal_is_immutable():
    p = principal_for_tests(uuid7())
    with pytest.raises(AttributeError):
        p.owner_id = uuid7()

def test_only_session_module_mints_principals():
    src = Path(kanakku.__file__).parent
    hits = [p for p in src.rglob("*.py") if "_from_session(" in p.read_text() and p.name != "principal.py"]
    assert all(p.match("platform/security/session.py") for p in hits)

# integration: a probe table ops.rls_probe (owner_id uuid, label text) is created as the migrator
# with apply_owner_rls statements and GRANT SELECT, INSERT TO kanakku_api, plus rows for owners A and B
def test_uow_sees_only_its_owner_rows(api_uow): ...          # principal A -> ["a"]
def test_uow_without_principal_sees_nothing(api_uow): ...    # principal None -> []
def test_uow_cannot_insert_for_another_owner(api_uow): ...   # insert owner_id=B under A -> DBAPIError (RLS check)
def test_uow_statement_timeout_cancels(api_uow): ...         # timeout 100 ms, pg_sleep(0.3) -> OperationalError
def test_uow_rolls_back_without_commit(api_uow): ...
```

- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/platform/test_principal.py tests/architecture -v && make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/platform backend/tests
git commit -m "feat(platform): add Principal and owner-scoped unit of work"
```

### Task 12: Audit writer

**Files:**
- Create: `backend/alembic/versions/0002_audit_events.py`, `backend/src/kanakku/platform/audit/__init__.py`, `writer.py`
- Modify: `backend/tests/integration/db/privileges.py`
- Test: `backend/tests/integration/audit/test_writer.py`

**Interfaces:**
- Consumes: `UnitOfWork`, `current_correlation_id`, `new_id`, and `apply_owner_rls`.
- Produces:
  - Types: `AuditResult = Literal["success", "failure", "denied"]`, `AuditActor = Literal["owner", "system", "cli"]`, and `AuditDetail = Mapping[str, str | int | bool]`.
  - `write_audit(uow: UnitOfWork, *, action: str, result: AuditResult = "success", object_type: str | None = None, object_id: UUID | None = None, details: AuditDetail | None = None, actor: AuditActor = "owner", owner_id: UUID | None = None) -> UUID`. The owner is `owner_id`, or else `uow.principal.owner_id`. With neither, it raises `ValueError`.
  - Table `audit.events`:
    - `id uuid pk`
    - `owner_id uuid not null`
    - `actor text not null check (actor in ('owner','system','cli'))`
    - `action text not null check (action ~ '^[a-z_]+(\.[a-z_]+)+$')`
    - `object_type text`, `object_id uuid`
    - `result text not null check (result in ('success','failure','denied'))`
    - `correlation_id text`
    - `details jsonb not null default '{}'`
    - `occurred_at timestamptz not null default now()`
    - Index on `(owner_id, occurred_at desc)` and forced RLS.
    - `GRANT INSERT, SELECT TO kanakku_api` only.

- [ ] **Step 1: Write the failing tests.**

```python
def test_write_audit_records_actor_and_correlation(api_uow): ...  # api_uow(principal_for_tests(A)); row has action, result, correlation_id == current
def test_write_audit_requires_owner(api_engine): ...  # UnitOfWork(principal=None), no owner_id -> ValueError
def test_api_role_cannot_update_or_delete_audit(engine_for): ...  # UPDATE/DELETE as kanakku_api -> InsufficientPrivilege
def test_audit_rows_are_owner_scoped(...): ...  # owner B cannot see owner A's rows
def test_action_format_is_enforced(...): ...  # action "Bad Action" -> IntegrityError
```

  Add to `EXPECTED_PRIVILEGES`: `("kanakku_api", "audit.events", "INSERT", True)`, `(… "UPDATE", False)`, `(… "DELETE", False)`, and `("kanakku_worker", "audit.events", "INSERT", False)`.
- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement** migration `0002` and `write_audit`, which does an insert with bound parameters inside `uow.session`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/alembic/versions/0002_audit_events.py backend/src/kanakku/platform/audit backend/tests
git commit -m "feat(audit): add append-only owner-scoped audit events"
```

### Task 13: Readiness checks and maintenance mode

**Files:**
- Create: `backend/src/kanakku/platform/db/maintenance.py`
- Modify: `backend/src/kanakku/platform/web/health.py`
- Test: `backend/tests/integration/platform/test_health.py`, `test_maintenance.py`

**Interfaces:**
- Produces:
  - `MaintenanceState(enabled: bool, reason: str | None)`, a frozen dataclass.
  - `maintenance_state(conn: Connection) -> MaintenanceState`.
  - `set_maintenance(conn: Connection, *, enabled: bool, reason: str | None) -> None`. It works only for roles that can update; the CLI runs it as the migrator.
  - `alembic_head(alembic_dir: Path) -> str`.
  - `build_ready_router(*, engine: Engine, expected_head: str) -> APIRouter`. `GET /health/ready` returns one of:
    - `200 {"status": "ready"}`
    - `200 {"status": "maintenance"}`
    - `503 {"status": "not_ready", "checks": {"database": bool, "migrations": bool}}`

- [ ] **Step 1: Write the failing tests.**
  - `test_ready_when_migrated`
  - `test_ready_reports_maintenance`: set the flag as the migrator, then expect `200` with `"maintenance"`.
  - `test_not_ready_when_database_unreachable`: an engine on port 1, expecting `503` and `checks.database is False`.
  - `test_not_ready_when_head_differs`: `expected_head="9999"`, expecting `checks.migrations is False`.
  - `test_api_role_cannot_change_maintenance`: `set_maintenance` as `kanakku_api` raises `InsufficientPrivilege`.
- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use `alembic.script.ScriptDirectory.from_config(Config()).get_current_head()` with `script_location` set to `alembic_dir`. Each check catches `sqlalchemy.exc.DBAPIError` only.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/platform backend/tests/integration/platform
git commit -m "feat(platform): add readiness checks and maintenance flag"
```

### Task 14: Identity domain rules

**Files:**
- Create: `backend/src/kanakku/modules/identity/__init__.py`, `domain/__init__.py`, `domain/login.py`, `domain/passwords.py`, `domain/totp.py`, `domain/recovery.py`, `domain/throttle.py`
- Test: `backend/tests/unit/identity/test_login.py`, `test_passwords.py`, `test_totp.py`, `test_recovery.py`, `test_throttle.py`

**Interfaces:**
- Produces:
  - `login.py`:
    - `normalize_login(raw: str) -> str`. It raises `ValidationFailed(errors=[FieldError(("login",), "invalid_login", ...)])` when the result does not match the pattern.
    - `login_fingerprint(login: str, key: bytes) -> bytes`, which is HMAC-SHA256 of the folded login under `key`. The key is `derive_key(app_key, b"login-fingerprint")`, so a password typed into the login field cannot be found again from a backup with a dictionary (Task 18 changed this from an unkeyed SHA-256).
  - `passwords.py`:
    - `MIN_PASSWORD_LENGTH = 12` and `MAX_PASSWORD_LENGTH = 1024`.
    - `normalize_password(pw: str) -> str`, which applies NFKC.
    - `validate_new_password(pw: str, *, field: str = "new_password") -> None`. It raises `ValidationFailed` with code `too_short` or `too_long`.
    - `hash_password(pw: str) -> str`.
    - `verify_password(stored_hash: str, pw: str) -> bool`. It returns False for a mismatch, an invalid hash, or input longer than `MAX_PASSWORD_LENGTH`.
    - `DUMMY_HASH: Final[str]`, for timing equalisation.
  - `totp.py`:
    - `TOTP_ISSUER = "Kanakkupilla"`.
    - `new_totp_secret() -> str`, which is `pyotp.random_base32(32)`.
    - `provisioning_uri(secret: str, login: str) -> str`.
    - `match_totp_step(secret: str, code: str, *, now: datetime, last_used_step: int | None) -> int | None`. It checks steps `t - 1`, `t`, and `t + 1`, compares with `hmac.compare_digest`, and accepts a step only if it is greater than `last_used_step`.
  - `recovery.py`:
    - `RECOVERY_CODE_COUNT = 10`.
    - `new_recovery_codes(count: int = 10) -> list[str]`.
    - `normalize_recovery_code(raw: str) -> str`.
    - `hash_recovery_code(code: str) -> str` and `verify_recovery_code(stored_hash: str, code: str) -> bool`.
  - `throttle.py`:
    - `FREE_FAILURES = 5`, `THROTTLE_WINDOW = timedelta(minutes=15)`, and `MAX_DELAY = timedelta(seconds=900)`.
    - `signin_delay(failures: int) -> timedelta`.
    - `retry_after_seconds(*, failures: int, last_failure_at: datetime | None, now: datetime) -> int`. It returns 0 when an attempt is allowed. Otherwise it returns the remaining delay in whole seconds, rounded up.

- [ ] **Step 1: Write the failing tests.** The TOTP golden values are RFC 6238 Appendix B (SHA-1, secret ASCII `12345678901234567890`), truncated to the last 6 digits.

```python
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
def at(s): return datetime.fromtimestamp(s, UTC)

def test_normalize_login_case_space_and_width():
    assert normalize_login(" Owner ") == "owner"
    assert normalize_login("ｏｗｎｅｒ") == "owner"

@pytest.mark.parametrize("bad", ["ab", "a b c", "-owner", "x" * 65])
def test_normalize_login_rejects(bad):
    with pytest.raises(ValidationFailed):
        normalize_login(bad)

def test_password_length_bounds():
    with pytest.raises(ValidationFailed) as e: validate_new_password("x" * 11)
    assert e.value.errors[0].code == "too_short"
    validate_new_password("x" * 12)
    with pytest.raises(ValidationFailed): validate_new_password("x" * 1025)

def test_password_nfkc_ligature_verifies_plain_form():
    assert verify_password(hash_password("ﬁsh-password-1"), "fish-password-1")

def test_verify_rejects_oversized_input_fast():
    assert verify_password(hash_password("x" * 12), "x" * 1025) is False

def test_totp_matches_rfc_vectors():
    assert match_totp_step(RFC_SECRET, "287082", now=at(59), last_used_step=None) == 1
    assert match_totp_step(RFC_SECRET, "081804", now=at(1111111109), last_used_step=None) == 37037036
    assert match_totp_step(RFC_SECRET, "005924", now=at(1234567890), last_used_step=None) == 41152263

def test_totp_rejects_replay_and_old_steps():
    assert match_totp_step(RFC_SECRET, "287082", now=at(59), last_used_step=1) is None
    assert match_totp_step(RFC_SECRET, "287082", now=at(89), last_used_step=0) == 1    # one step back is allowed
    assert match_totp_step(RFC_SECRET, "287082", now=at(119), last_used_step=0) is None  # two steps back
    assert match_totp_step(RFC_SECRET, "28708a", now=at(59), last_used_step=None) is None

def test_recovery_codes_format_and_uniqueness():
    codes = new_recovery_codes()
    assert len(set(codes)) == 10 and all(re.fullmatch(r"[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}", c) for c in codes)
    assert normalize_recovery_code(" ABCD EFGH-ijkl ") == "abcd-efgh-ijkl"

@pytest.mark.parametrize(("failures", "seconds"), [(0, 0), (5, 0), (6, 1), (7, 2), (15, 512), (16, 900), (100, 900)])
def test_signin_delay(failures, seconds):
    assert signin_delay(failures) == timedelta(seconds=seconds)

def test_retry_after_rounds_up_and_releases():
    now = at(1_000)
    assert retry_after_seconds(failures=6, last_failure_at=now - timedelta(milliseconds=500), now=now) == 1
    assert retry_after_seconds(failures=6, last_failure_at=now - timedelta(seconds=2), now=now) == 0
```

- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/identity -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above. Hash with `argon2.PasswordHasher()` and its defaults. For each TOTP step, compute the code with `pyotp.TOTP(secret).at(step * 30)`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/modules/identity backend/tests/unit/identity
git commit -m "feat(identity): add login, password, TOTP, recovery-code, and throttle rules"
```

### Task 15: Identity schema and sign-in functions

**Files:**
- Create: `backend/alembic/versions/0003_identity.py`, `backend/src/kanakku/modules/identity/models.py`
- Create: `backend/tests/factories/identity.py`
- Modify: `backend/src/kanakku/platform/db/migration_helpers.py` (add `"identity.signin_attempts"` to `NON_OWNED_TABLES`), `backend/tests/integration/db/privileges.py`
- Test: `backend/tests/integration/identity/test_identity_schema.py`

**Interfaces:**
- Consumes: `apply_owner_rls` and `Sealer`.
- Produces tables:
  - `identity.owners`:
    - `id uuid pk`, `login text not null unique check (login = lower(login))`, `password_hash text not null`, `totp_secret_ct bytea not null`, `totp_last_step bigint not null default 0`, `created_at timestamptz not null default now()`, `version int not null default 1`.
    - `create unique index owners_single_owner on identity.owners ((true))`.
    - RLS on `id`.
  - `identity.recovery_codes`: `id`, `owner_id` (FK to owners, `ON DELETE CASCADE`), `code_hash text not null`, `used_at timestamptz`, `created_at`. RLS.
  - `identity.sessions`: `id`, `owner_id` (FK, cascade), `token_hash bytea not null unique check (octet_length(token_hash) = 32)`, `created_at`, `last_seen_at`, `absolute_expires_at`, `revoked_at`, `step_up_at`, and `user_agent_class text not null check (user_agent_class in ('desktop','mobile','other'))`. RLS.
  - `identity.totp_enrolments`: `id`, `owner_id` (FK, cascade), `secret_ct bytea not null`, `expires_at timestamptz not null`, `consumed_at timestamptz`. RLS.
  - `identity.signin_attempts`: `id uuid pk`, `login_hash bytea not null`, `succeeded boolean not null`, `reason text not null check (reason in ('ok','bad_credentials','bad_code','stepup_failed'))`, `at timestamptz not null`. Index on `(succeeded, at)`. No RLS and no runtime grants.
- Produces functions. Each is `SECURITY DEFINER`, `SET search_path = pg_catalog, pg_temp`, uses fully qualified names, validates every argument, runs `REVOKE EXECUTE ... FROM PUBLIC`, and has `GRANT EXECUTE ... TO kanakku_api`:
  - `identity.signin_lookup(p_login text) RETURNS TABLE(owner_id uuid, password_hash text, totp_secret_ct bytea, totp_last_step bigint, version int)`. Migration `0003` has no `version` column in the result. Migration `0004` (Task 20) adds it, so the caller can pass it back to `open_session` (ADR 0002).
  - `identity.signin_throttle_state(p_since timestamptz) RETURNS TABLE(failures int, last_failure_at timestamptz)`
  - `identity.record_signin_failure(p_attempt_id uuid, p_login_hash bytea, p_reason text, p_at timestamptz, p_audit_id uuid, p_correlation_id text) RETURNS void`
    - The reason must be `bad_credentials`, `bad_code`, `stepup_failed`, or `throttled`.
    - `throttled` writes an audit row only.
    - The audit row goes to the single owner, if one exists. Its action is `auth.signin`, or `auth.step_up` for `stepup_failed`. Its result is `failure` and its details are `{"reason": ...}`.
  - `identity.signin_recovery_codes(p_owner_id uuid) RETURNS TABLE(code_id uuid, code_hash text)`, for unused codes only.
  - `identity.open_session(p_session_id uuid, p_owner_id uuid, p_token_hash bytea, p_at timestamptz, p_absolute_expires_at timestamptz, p_totp_step bigint, p_recovery_code_id uuid, p_user_agent_class text, p_attempt_id uuid, p_login_hash bytea, p_audit_id uuid, p_correlation_id text, p_expected_version int) RETURNS void`. Migration `0003` has no `p_expected_version`. Migration `0004` (Task 20) drops and creates the function with it (ADR 0002).
    - `p_expected_version` must be a positive integer, or it raises `22023`. After it locks the owner row (`FOR UPDATE`), it raises SQLSTATE `KP003` with the message `credentials_changed` when `identity.owners.version` differs. Nothing is written then.
    - Exactly one of `p_totp_step` and `p_recovery_code_id` must be set.
    - With a TOTP step, it advances `totp_last_step` only while it is less than `p_totp_step`. Otherwise it raises SQLSTATE `KP001` with the message `totp_replay`.
    - With a recovery code, it burns the unused code, or raises `KP002` with `recovery_code_used`. It then revokes all other sessions.
    - The three expected refusals are `KP001`, `KP002`, and `KP003`. A wrong argument raises `22023`, and an owner scope that names another owner raises `42501`.
    - It inserts the session, a successful attempt, and the audit row `auth.signin` with result `success` and details `{"method": "totp" | "recovery_code"}`.
  - `identity.resolve_session(p_token_hash bytea, p_at timestamptz, p_idle_seconds int) RETURNS TABLE(session_id uuid, owner_id uuid, step_up_at timestamptz)`. It runs `UPDATE ... SET last_seen_at = p_at` where the session is not revoked, `p_at < absolute_expires_at`, and `p_at < last_seen_at + make_interval(secs => p_idle_seconds)`, then returns the row.
- Produces grants to `kanakku_api`:
  - `owners`: SELECT, and UPDATE on `password_hash`, `totp_secret_ct`, `totp_last_step`, and `version`.
  - `recovery_codes`: SELECT, INSERT, DELETE, and UPDATE on `used_at`.
  - `sessions`: SELECT, and UPDATE on `revoked_at` and `step_up_at`.
  - `totp_enrolments`: SELECT, INSERT, and UPDATE on `consumed_at`.
- Produces the factory `seed_owner(migrator_engine: Engine, sealer: Sealer, *, login: str = "owner", password: str = OWNER_PASSWORD, totp_secret: str = RFC_SECRET) -> SeededOwner`, with fields `owner_id`, `login`, `password`, `totp_secret`, and `recovery_codes: list[str]`. The same file, `tests/factories/identity.py`, also defines `OWNER_PASSWORD = "correct horse battery"` and `RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"`.

- [ ] **Step 1: Write the failing tests** (as `kanakku_api` unless noted):
  - `test_single_owner_invariant`: a second insert as the migrator raises `IntegrityError`.
  - `test_api_role_reads_no_owner_without_principal`
  - `test_signin_lookup_finds_owner_by_login` (and none for an unknown login)
  - `test_open_session_rejects_totp_replay`: SQLSTATE `KP001`.
  - `test_open_session_with_recovery_code_burns_it_and_revokes_others`: a second use gives `KP002`.
  - `test_open_session_requires_exactly_one_factor`
  - `test_resolve_session_idle_and_absolute_expiry`: touches at +29 min pass, a 31-minute gap fails, and 20-minute touches stop at 12 h.
  - `test_resolve_session_ignores_revoked`
  - `test_api_role_cannot_touch_signin_attempts`: `InsufficientPrivilege`.
  - `test_record_signin_failure_writes_owner_audit`
  - `test_throttled_reason_does_not_count_as_failure`

  Extend `EXPECTED_PRIVILEGES`: `("kanakku_api", "identity.sessions", "DELETE", False)`, `("kanakku_api", "identity.signin_attempts", "SELECT", False)`, and `("kanakku_ai", "identity.owners", "SELECT", False)`.
- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement** migration `0003` in plain SQL through `op.execute`, the SQLAlchemy `Table` objects in `models.py` (schema `identity`), and the factory, which inserts as the migrator and seals the TOTP secret with `aad = owner_id.bytes + b"/totp"`.
- [ ] **Step 4: Run the tests to see them pass.** The Task 10 guards also cover the new tables and functions. Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/alembic/versions/0003_identity.py backend/src/kanakku backend/tests
git commit -m "feat(identity): add owner, session, and recovery tables with definer sign-in functions"
```

### Task 16: Admin CLI

**Files:**
- Create: `backend/src/kanakku/entrypoints/cli.py`, `backend/src/kanakku/modules/identity/commands.py` (admin part), `backend/src/kanakku/modules/identity/public/__init__.py`, `public/commands.py`
- Test: `backend/tests/integration/cli/test_cli.py`
- Modify: `Makefile` (add `create-owner LOGIN=<name>`, `maintenance-on`, and `maintenance-off`, each run through the `migrate` service)

**Interfaces:**
- Consumes: `Sealer`, `new_totp_secret`, `provisioning_uri`, `new_recovery_codes`, `hash_password`, `hash_recovery_code`, `write_audit`, and `set_maintenance`.
- Produces:
  - `OwnerCreated(owner_id: UUID, login: str, totp_secret: str, provisioning_uri: str, recovery_codes: list[str])`.
  - `create_owner(uow: UowFactory, sealer: Sealer, clock: Clock, *, login: str, password: str) -> OwnerCreated`. It raises `Conflict(code="owner_exists")`.
  - `revoke_all_sessions_admin(uow: UowFactory, clock: Clock) -> int`.
  - `main(argv: Sequence[str] | None = None) -> int`, with these subcommands:
    - `create-owner --login LOGIN [--password-stdin] [--output text|json]`
    - `revoke-sessions`
    - `maintenance on [--reason TEXT]`
    - `maintenance off`

    Exit codes: 0 for success, 2 for usage, 3 when the owner exists, and 4 for a validation failure.
  - Audit actions: `cli.owner_created`, `cli.sessions_revoked`, and `cli.maintenance_changed`, with actor `cli` and the owner if one exists.

- [ ] **Step 1: Write the failing tests.** They run as the migrator and use `monkeypatch` for stdin and settings.
  - `test_create_owner_json_output`: parse stdout JSON. Expect 10 codes, stored hashes that differ from the plain codes, and a TOTP secret that opens with the sealer and AAD.
  - `test_create_owner_twice_exits_3`
  - `test_create_owner_rejects_short_password_exits_4`
  - `test_revoke_sessions_revokes_all`
  - `test_maintenance_on_off_writes_audit`
- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement** with `argparse`. Read the password with `getpass` twice, or with `--password-stdin` from one line of stdin. Print the codes once, under the line `Store these now. They are shown once.`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/entrypoints/cli.py backend/src/kanakku/modules/identity backend/tests/integration/cli Makefile
git commit -m "feat(cli): add create-owner, revoke-sessions, and maintenance commands"
```

### Task 17: Security gate

**Files:**
- Create: `backend/src/kanakku/platform/security/csrf.py`, `session.py`, `backend/src/kanakku/platform/web/gate.py`, `dependencies.py`
- Test: `backend/tests/unit/platform/test_csrf.py`, `backend/tests/integration/platform/test_gate.py`

**Interfaces:**
- Consumes: `Principal._from_session`, `UowFactory`, `Clock`, `derive_key`, and `maintenance_state`.
- Produces:
  - `CSRF_HEADER: Final = "X-CSRF-Token"`.
  - `csrf_token_for(session_token: str, key: bytes) -> str` and `csrf_matches(session_token: str, presented: str | None, key: bytes) -> bool`.
  - `SESSION_COOKIE: Final = "__Host-kp_session"`, `new_session_token() -> str`, and `hash_session_token(token: str) -> bytes`.
  - `SessionContext(principal: Principal, step_up_at: datetime | None)`.
  - `resolve_session(uow: UowFactory, token: str, *, now: datetime, idle: timedelta) -> SessionContext | None`. It calls `identity.resolve_session` and commits.
  - `PUBLIC_ROUTES: Final[frozenset[tuple[str, str]]]`, `MAINTENANCE_EXEMPT: Final = frozenset({("POST", "/api/v1/auth/sign-out")})`, and `SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})`.
  - `GateConfig(public_origin: str, csrf_key: bytes, session_idle: timedelta, uow: UowFactory, clock: Clock, maintenance: Callable[[], bool])`, read from `request.app.state.gate`.
  - `security_gate(request: Request) -> None`. It runs these checks in order:
    1. For unsafe methods: Origin equality, or `Forbidden(code="origin_mismatch")`.
    2. Public routes: maintenance applies to unsafe methods, then return.
    3. The session cookie, or `Unauthenticated`.
    4. `resolve_session`, or `Unauthenticated`.
    5. Set `request.state.principal`, `.session_token`, and `.step_up_at`.
    6. For unsafe methods: the CSRF header, or `Forbidden(code="csrf_failed")`.
    7. For unsafe methods: maintenance gives `Unavailable(retry_after=60)` unless the route is exempt.
  - `current_principal(request: Request) -> Principal`, `STEP_UP_WINDOW: Final = timedelta(minutes=5)`, and `require_step_up(request: Request) -> Principal`, which raises `StepUpRequired`.

- [ ] **Step 1: Write the failing tests.** The module-local fixtures `client` and `signed_client` build `create_app(dependencies=[Depends(security_gate)])` with test routes `GET /api/v1/probe` and `POST /api/v1/probe`, plus a stub `POST /api/v1/auth/sign-in` (the real route arrives in Task 18). They also set up a seeded owner and a session opened through `identity.open_session`. The clock is `FixedClock(2026-12-10T10:00:00Z)` and the client is `TestClient(base_url="https://kanakku.test")`. The fixtures `clock` (function scope) and `set_maintenance(enabled, reason=None)` (a fixture that returns a callable and writes as the migrator) live in `backend/tests/integration/conftest.py`, next to `sealer` and `api_client`, so every later test module can use them.

```python
def test_csrf_token_is_bound_to_session_and_key():
    assert csrf_token_for("tok-a", K) == csrf_token_for("tok-a", K) != csrf_token_for("tok-b", K)
    assert not csrf_matches("tok-a", None, K) and not csrf_matches("tok-a", "", K)

def test_gate_requires_session(client): ...  # GET without cookie -> 401 unauthenticated
def test_gate_accepts_valid_session(signed_client): ...  # GET -> 200, principal owner == seeded owner
def test_gate_requires_csrf_on_unsafe(signed_client): ...  # POST without header -> 403 csrf_failed

@pytest.mark.parametrize("origin", [None, "null", "https://kanakku.test.evil.com", "http://kanakku.test"])
def test_gate_rejects_origin_variants(signed_client, origin): ...  # POST with CSRF -> 403 origin_mismatch

def test_gate_rejects_session_after_idle_gap(signed_client, clock):
    clock.advance(timedelta(minutes=31))
    assert signed_client.get("/api/v1/probe").status_code == 401

def test_gate_maintenance_blocks_writes_not_reads(signed_client, set_maintenance): ...  # POST 503 + Retry-After 60, GET 200
def test_gate_public_route_still_checks_origin(client): ...  # POST /api/v1/auth/sign-in with a bad Origin -> 403
```

- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/unit/platform/test_csrf.py -v && make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above. Find the route template from `request.scope["route"].path`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/platform backend/tests
git commit -m "feat(security): add session gate with CSRF, Origin, and maintenance checks"
```

### Task 18: Sign-in

**Files:**
- Create: `backend/src/kanakku/modules/identity/public/schemas.py`, `deps.py`, `repository.py`, `router.py`, `errors.py`, `queries.py`, and `backend/src/kanakku/entrypoints/api.py`
- Modify: `backend/src/kanakku/modules/identity/commands.py`, `backend/tests/integration/conftest.py` (add `api_settings`, `clock`, `api_client`, and `signed_in` fixtures)
- Test: `backend/tests/integration/identity/test_sign_in.py`

**Interfaces:**
- Consumes: Tasks 11 to 17.
- Produces these schemas. All use `ConfigDict(extra="forbid")`:
  - `SignInRequest`:
    - Fields: `login` (max 128), `password` (max 1024), `totp_code` (`^\d{6}$` or None), and `recovery_code` (max 32 or None).
    - Exactly one of `totp_code` and `recovery_code` must be set, or the request gets `422`.
  - `SessionView(session_id: UUID, login: str, csrf_token: str, absolute_expires_at: datetime, step_up_valid_until: datetime | None)`.
- Produces the code:
  - `IdentityDeps(uow: UowFactory, clock: Clock, sealer: Sealer, csrf_key: bytes, session_idle: timedelta, session_absolute: timedelta, fingerprint_key: bytes)`, where `fingerprint_key = derive_key(app_key, b"login-fingerprint")` and `get_identity_deps(request: Request) -> IdentityDeps`, read from `request.app.state.identity`.
  - `SignInOutcome(session_token: str, view: SessionView)`.
  - `sign_in(deps: IdentityDeps, req: SignInRequest, *, user_agent: str | None) -> SignInOutcome`. Failure paths commit the failure record, then raise. Unknown logins verify against `DUMMY_HASH`. The database errors `KP001`, `KP002`, and `KP003` map to `Unauthenticated("Sign-in failed.")`, and the failure is recorded. `KP003` is new in migration `0004` (Task 20): the credentials changed after sign-in read them.
  - `classify_user_agent(ua: str | None) -> Literal["desktop", "mobile", "other"]`: `"Mobi"` gives mobile, `"Mozilla"` gives desktop, and anything else gives other.
  - `router = APIRouter(prefix="/api/v1/auth")` with `POST /sign-in`, which returns `200 SessionView` and sets the cookie (Global Constraints) with `max_age = absolute seconds`.
  - `build_app(settings: Settings | None = None, *, clock: Clock | None = None, extra_routers: Sequence[APIRouter] = ()) -> FastAPI`. It wires the engine (`pool_size=10`, `application_name="kanakku-api"`), the unit-of-work factory, the sealer, `csrf_key = derive_key(sealer.master_key(), b"csrf")`, the gate, identity, the ready router, and `configure_logging(service="api")`. Uvicorn runs it with `--factory kanakku.entrypoints.api:build_app`.

- [ ] **Step 1: Write the failing tests.** The clients send `Origin: https://kanakku.test`. Codes come from `pyotp.TOTP(RFC_SECRET).at(clock.now())`.
  - `test_sign_in_with_totp_sets_host_cookie`: `Set-Cookie` contains `__Host-kp_session=`, `Secure`, `HttpOnly`, `SameSite=lax`, and `Path=/`. The body has `csrf_token`. One session row exists, and audit `auth.signin` is `success`.
  - `test_wrong_password_and_unknown_login_look_identical`: both `401`. The bodies are equal after removing `correlation_id`, with `detail == "Sign-in failed."`.
  - `test_wrong_totp_is_rejected_and_recorded`
  - `test_totp_code_cannot_be_used_twice`: a second sign-in in the same step gets `401`.
  - `test_recovery_code_sign_in_revokes_other_sessions_and_burns_code`
  - `test_sign_in_requires_exactly_one_code`: `422` both ways.
  - `test_sign_in_rejects_oversized_password_with_422`: 1,025 characters.
  - `test_sign_in_normalizes_login`: `" OWNER "` works.
  - `test_sign_in_is_throttled_after_five_failures`: 6 failures, then an immediate attempt gets `429` with `Retry-After >= 1`. After `clock.advance(seconds=2)`, a correct sign-in gets `200`.
- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above. Repository functions call the Task 15 SQL functions with bound parameters.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku backend/tests
git commit -m "feat(identity): add password and TOTP sign-in with throttling and audit"
```

### Task 19: Session routes and step-up

**Files:**
- Modify: `backend/src/kanakku/modules/identity/{public/schemas.py, commands.py, queries.py, router.py, repository.py}`
- Test: `backend/tests/integration/identity/test_sessions.py`

**Interfaces:**
- Produces these schemas:
  - `SessionListItem(session_id: UUID, created_at: datetime, last_seen_at: datetime, user_agent_class: str, current: bool)` and `SessionList(items: list[SessionListItem])`, capped at 100 and sorted by `last_seen_at desc`.
  - `RevokeAllRequest(keep_current: bool = True)` and `StepUpRequest(password: str, totp_code: str)`.
- Produces queries:
  - `current_session(deps, principal, session_token: str) -> SessionView`, with `csrf_token` recomputed.
  - `list_sessions(deps, principal) -> SessionList`.
- Produces commands:
  - `sign_out(deps, principal) -> None`
  - `revoke_sessions(deps, principal, *, keep_current: bool) -> int`
  - `step_up(deps, principal, req: StepUpRequest) -> None`. A failure is recorded as `stepup_failed` and counts toward the throttle.
- Produces routes:
  - `GET /api/v1/auth/session`
  - `POST /api/v1/auth/sign-out`: `204`, and clears the cookie with `Max-Age=0`.
  - `GET /api/v1/auth/sessions`
  - `POST /api/v1/auth/sessions/revoke-all`: `204`.
  - `POST /api/v1/auth/step-up`: `204`.
- Produces audit actions: `auth.signout`, `auth.sessions_revoked`, and `auth.step_up`.

- [ ] **Step 1: Write the failing tests.**
  - `test_current_session_returns_same_csrf_as_sign_in`
  - `test_sign_out_revokes_and_clears_cookie`: the next request gets `401`.
  - `test_sign_out_works_in_maintenance`
  - `test_list_sessions_marks_current`
  - `test_revoke_all_keep_current`: the other client gets `401` and this one `200`.
  - `test_revoke_all_including_current`: both get `401` (ACC-03).
  - `test_step_up_success_sets_window`: `step_up_valid_until == now + 5 min`.
  - `test_step_up_wrong_code_is_401_and_counted`
- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement.** Writes run under the principal's unit of work, so RLS scopes them. Each command writes its audit row in the same unit of work.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/modules/identity backend/tests/integration/identity
git commit -m "feat(identity): add session listing, sign-out, revoke-all, and step-up"
```

### Task 20: Credential changes

**Files:**
- Modify: `backend/src/kanakku/modules/identity/{public/schemas.py, commands.py, router.py, repository.py}`. The Task 15 grants already cover the writes. One migration is needed for the credential version: `backend/alembic/versions/0004_credential_version.py` (ADR 0002).
- Test: `backend/tests/integration/identity/test_credentials.py`

**Interfaces:**
- Produces these schemas:
  - `PasswordChangeRequest(new_password: str)` and `RecoveryCodesView(codes: list[str])`.
  - `TotpEnrolmentView(enrolment_id: UUID, secret: str, provisioning_uri: str, expires_at: datetime)` and `TotpConfirmRequest(totp_code: str)`.
  - `TOTP_ENROLMENT_TTL: Final = timedelta(minutes=10)`.
- Produces commands. Each requires step-up, revokes all other sessions, increments `owners.version`, and writes audit `auth.password_changed`, `auth.recovery_codes_regenerated`, or `auth.totp_reenrolled`:
  - `change_password(deps, principal, req) -> None`
  - `regenerate_recovery_codes(deps, principal) -> RecoveryCodesView`, which deletes the old codes
  - `start_totp_enrolment(deps, principal) -> TotpEnrolmentView`
  - `confirm_totp_enrolment(deps, principal, enrolment_id: UUID, req) -> None`. It raises `NotFound` for an unknown ID and `Conflict(code="enrolment_expired")` after the TTL. On success, `totp_last_step` becomes the matched step.
- Produces routes, all `Depends(require_step_up)`:
  - `POST /api/v1/auth/password`: `204`.
  - `POST /api/v1/auth/recovery-codes`: `200`.
  - `POST /api/v1/auth/totp/enrolments`: `201`.
  - `POST /api/v1/auth/totp/enrolments/{enrolment_id}/confirm`: `204`.

- [ ] **Step 1: Write the failing tests.**
  - `test_credential_changes_require_step_up`: each route gets `401 step_up_required`.
  - `test_change_password_revokes_others_and_swaps_password`: the old password then fails sign-in and the new one works.
  - `test_change_password_validates_length`: `422` with `loc == ["new_password"]`.
  - `test_regenerate_recovery_codes_invalidates_old_codes`
  - `test_totp_reenrolment_confirms_with_new_secret`: the old secret then fails sign-in.
  - `test_totp_enrolment_expires`: `409 enrolment_expired` after an 11-minute advance.
  - `test_totp_enrolment_unknown_id_is_404`
- [ ] **Step 2: Run the tests to see them fail.** Run `make test-int`. Expected: FAIL.
- [ ] **Step 3: Implement.** Pending enrolment secrets are sealed with `aad = owner_id.bytes + b"/totp-enrolment/" + enrolment_id.bytes`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku/modules/identity backend/tests/integration/identity
git commit -m "feat(identity): add step-up protected password, recovery-code, and TOTP changes"
```

### Task 21: Route inventory and error-shape tests

**Files:**
- Test: `backend/tests/integration/api/test_route_inventory.py`, `backend/tests/integration/api/test_error_shape.py`

**Interfaces:**
- Consumes: `build_app(extra_routers=...)`, `PUBLIC_ROUTES`, and the `signed_in` fixture.

- [ ] **Step 1: Write the tests.** Enumerate every route of `build_app()` with `fastapi.routing.iter_route_contexts(app.routes)`, not with `app.routes` or `app.openapi()`: FastAPI 0.166 leaves include prefixes out of `scope["route"].path`, and `app.openapi()` hides `include_in_schema=False` routes. Fail when a route that is reachable through a gated router is not an `APIRoute`, because the gate is a FastAPI dependency and a plain Starlette route would bypass it. Replace each `{param}` with a random UUID.
  - `test_every_non_public_route_requires_session`: without a cookie, the response is `401` with code `unauthenticated`.
  - `test_every_unsafe_route_requires_csrf`: with a session cookie and no CSRF header, the response is `403` with `csrf_failed`.
  - `test_every_unsafe_route_requires_origin`, including sign-in: a valid cookie and CSRF with `Origin: https://evil.test` gets `403 origin_mismatch`.
  - `test_public_routes_match_allowlist`: the set of (method, template) pairs that answer something other than `401` without a cookie equals `PUBLIC_ROUTES`.
  - `test_error_bodies_are_safe`: across the responses above, plus a forced `Unexpected` from an `extra_routers` route that raises `RuntimeError("SELECT secret FROM x")`:
    - the content type is `application/problem+json`
    - the keys are a subset of the allowed set
    - the text contains none of `Traceback`, `psycopg`, `sqlalchemy`, `SELECT`, or `/home/`
- [ ] **Step 2: Run them.** Run `make test-int`. Expected: PASS. A failure here is a real gap in Tasks 17 to 20. Fix it there, not in the test.
- [ ] **Step 3: Commit.**

```bash
git add backend/tests/integration/api
git commit -m "test(api): add route inventory and safe error-shape checks"
```

### Task 22: OpenAPI export and generated client

**Files:**
- Create: `backend/src/kanakku/entrypoints/export_openapi.py`, `packages/api-client/package.json` (name `@kanakku/api-client`), `packages/api-client/openapi-ts.config.ts`, `packages/api-client/openapi.json` (generated), `packages/api-client/src/generated/**` (generated and committed)
- Test: `backend/tests/contract/test_openapi_snapshot.py`, and `backend/tests/integration/api/test_api_fuzz.py`, which needs the database fixtures
- Modify: `backend/src/kanakku/modules/identity/router.py` (add `responses=PROBLEM_RESPONSES` on every route), `Makefile` (add `gen-client` and `test-contract`)

**Interfaces:**
- Produces:
  - `main(argv: Sequence[str] | None = None) -> int` in `export_openapi.py`. It writes `build_app(<offline settings>).openapi()` as JSON with `sort_keys=True` and `indent=2` to the path argument. Offline settings mean no database connection at import time.
  - The `packages/api-client` exports: types, fetch client, SDK functions, Zod schemas, and TanStack Query options. The plugins are `@hey-api/client-fetch`, `@hey-api/typescript`, `@hey-api/sdk`, `zod`, and `@tanstack/react-query`.

- [ ] **Step 1: Write the failing tests.**
  - `test_committed_openapi_matches_app`: the parsed `packages/api-client/openapi.json` equals `json.loads(json.dumps(app.openapi(), sort_keys=True))`.
  - `test_every_operation_documents_problem_responses`: each operation has a `401` (except `PUBLIC_ROUTES`) and a `422` response with `application/problem+json`.
  - `test_api_fuzz`: Schemathesis loads the schema from `app.openapi()` and runs every operation in-process against the ASGI app, with the signed-in session cookie, the CSRF header, and the Origin header. It uses at most 50 examples per operation and the checks `not_a_server_error` and `response_schema_conformance`.
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/contract -v`. Expected: FAIL (no `openapi.json`).
- [ ] **Step 3: Implement.**
  - `make gen-client` runs `uv run python -m kanakku.entrypoints.export_openapi ../packages/api-client/openapi.json` and then `pnpm --filter @kanakku/api-client generate`.
  - `make test-contract` runs `pytest tests/contract`, then `make gen-client`, then `git diff --exit-code packages/api-client`. The fuzz test runs with `make test-int`.
- [ ] **Step 4: Run the tests to see them pass.** Run `make gen-client && make test-contract`. Expected: PASS, with no diff.
- [ ] **Step 5: Commit.**

```bash
git add backend/src/kanakku packages/api-client backend/tests/contract backend/tests/integration/api Makefile pnpm-lock.yaml
git commit -m "feat(contract): export OpenAPI and generate the typed web client"
```

### Task 23: Web toolchain

**Files:**
- Create: `apps/web/package.json` (name `web`), `tsconfig.json` (strict, `noUncheckedIndexedAccess`), `vite.config.ts` (React plugin, `@tailwindcss/vite`, Vitest jsdom with setup), `index.html`, `eslint.config.js`
- Create: `apps/web/src/main.tsx`, `src/app/App.tsx`, `src/app/router.tsx`, `src/app/queryClient.ts`, `src/app/providers.tsx`, `src/routes/root.tsx`, `src/test/setup.ts`
- Test: `apps/web/src/test/eslint-rules.test.ts`
- Modify: `Makefile` (`lint`, `typecheck`, and `test-unit` also run the web steps)

**Interfaces:**
- Produces:
  - `router` and `queryClient` exports.
  - `queryClient` has `defaultOptions.mutations.retry = 0`. Queries retry up to once, never on `401`. There is no persister.
  - The code-based route tree in `app/router.tsx`. Later tasks attach routes there.

- [ ] **Step 1: Write the failing test.** `eslint-rules.test.ts` runs ESLint on text snippets with chosen file paths.

```ts
it.each([
  ["src/features/auth/x.ts", "localStorage.setItem('a','b')", "no-restricted-globals"],
  ["src/features/auth/x.tsx", "import * as D from '@radix-ui/react-dialog'", "no-restricted-imports"],
  ["src/features/auth/x.tsx", "export const A = () => <div dangerouslySetInnerHTML={{__html: ''}} />", "react/no-danger"],
  ["src/features/auth/x.ts", "new Intl.NumberFormat('en').format(1)", "no-restricted-syntax"],
  ["src/features/auth/x.ts", "import { x } from '../../features/settings/components/y'", "import/no-restricted-paths"],
])("%s rejects %s", async (filePath, code, ruleId) => {
  const [result] = await eslint.lintText(code, { filePath });
  expect(result.messages.map((m) => m.ruleId)).toContain(ruleId);
});
it("allows radix inside shared/ui", async () => {
  const [r] = await eslint.lintText("import * as D from '@radix-ui/react-dialog'", { filePath: "src/shared/ui/primitives/dialog.tsx" });
  expect(r.messages.filter((m) => m.ruleId === "no-restricted-imports")).toEqual([]);
});
```

- [ ] **Step 2: Run the test to see it fail.** Run `pnpm --filter web exec vitest run src/test/eslint-rules.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement the ESLint configuration.**
  - typescript-eslint `strictTypeChecked`, `react-hooks`, and `jsx-a11y`.
  - `react/no-danger`.
  - `no-restricted-globals` and `no-restricted-properties` for `localStorage`, `sessionStorage`, `indexedDB`, and `caches`.
  - `no-restricted-imports` for `@radix-ui/*`, `recharts`, `cmdk`, `vaul`, `sonner`, and `react-day-picker`, overridden off for `src/shared/ui/**`.
  - `no-restricted-syntax` for `Intl.NumberFormat`, `.toLocaleString(`, and `.toFixed(`, overridden off for `src/shared/money/**`.
  - `import/no-restricted-paths` zones:
    - `src/features/<a>` cannot import `src/features/<b>`.
    - `src/shared` cannot import `src/features` or `src/routes`.
- [ ] **Step 4: Run it to see it pass.** Run `pnpm --filter web exec vitest run && pnpm --filter web exec tsc --noEmit && pnpm --filter web exec eslint .`. Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add apps/web Makefile pnpm-lock.yaml
git commit -m "build(web): add Vite React app with strict TypeScript and boundary lint rules"
```

### Task 24: Theme tokens and design checks

**Files:**
- Create: `apps/web/src/shared/ui/theme.css` (DESIGN.md Section 15, verbatim), `apps/web/scripts/design-token-rules.mjs`, `apps/web/scripts/check-design-tokens.mjs`
- Test: `apps/web/src/shared/ui/theme.contrast.test.ts`, `apps/web/scripts/design-token-rules.test.ts`
- Modify: `apps/web/src/app/App.tsx` (import `theme.css` once), `Makefile` (`lint` runs `node apps/web/scripts/check-design-tokens.mjs`)

**Interfaces:**
- Produces:
  - `findViolations(source: string): Array<{ line: number; match: string }>` in `design-token-rules.mjs`. It matches hex colours `#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b`, `rgba?\(`, `hsla?\(`, `oklch\(`, `\b(?:bg|text|border|fill|stroke|ring|from|via|to)-\[#`, `\bdark:`, and `prefers-color-scheme`.
  - `check-design-tokens.mjs` scans `apps/web/src/**/*.{ts,tsx,css}` except `shared/ui/theme.css`, and exits 1 with `file:line: match`.

- [ ] **Step 1: Write the failing tests.**
  - The contrast test parses `--name: #rrggbb;` pairs from `theme.css`. It computes WCAG ratios, alpha-compositing `ember-wash` (ember at 12%) over `card`. It asserts these thresholds from DESIGN 17:
    - `foreground`, `muted-foreground`, `subtle-foreground`, and `ember` reach 4.5 or more on `background`, `card`, `popover`, and `surface-3`.
    - `input` reaches 3 or more on all four surfaces.
    - `on-ember` reaches 4.5 or more on `ember`, `ember-hover`, and `ember-pressed`.
    - `primary-foreground` reaches 4.5 or more on `primary`, `primary-hover`, and `primary-pressed`.
    - `chart-4` on `card` reaches 3 or more.
    - `ember` on `ember-wash` over `card` reaches 4.5 or more.
    - White on `ember` stays below 4.5. This records that the pairing is forbidden.
  - The rules test covers:
    - `findViolations("color: #FF5A1F")` has one hit.
    - `"bg-[#000]"` and `"dark:bg-card"` each have one hit.
    - `"var(--ember)"` has none.
- [ ] **Step 2: Run the tests to see them fail.** Run `pnpm --filter web exec vitest run src/shared/ui scripts`. Expected: FAIL.
- [ ] **Step 3: Implement.** Copy DESIGN 15 exactly, then write both scripts.
- [ ] **Step 4: Run the tests to see them pass.** Run `pnpm --filter web exec vitest run && node apps/web/scripts/check-design-tokens.mjs`. Expected: PASS, exit 0.
- [ ] **Step 5: Commit.**

```bash
git add apps/web Makefile
git commit -m "feat(web): add dark theme tokens with contrast and raw-colour checks"
```

### Task 25: Shared UI for M0 and the /_design route

**Files:**
- Create: `apps/web/components.json` (shadcn aliases point at `src/shared/ui/primitives`)
- Create: `apps/web/src/shared/ui/primitives/{button,input,label,form-field,toaster}.tsx`, `apps/web/src/shared/lib/cn.ts`
- Create: `apps/web/src/shared/ui/status/{StatusBadge,EmptyState,ErrorState}.tsx`, `apps/web/src/shared/ui/icons.ts`
- Create: `apps/web/src/shared/ui/layout/{AppShell,Sidebar,BottomTabs,PageHeader}.tsx`, `apps/web/src/shared/ui/index.ts`
- Create: `apps/web/src/routes/_design/DesignPage.tsx`
- Modify: `apps/web/src/app/router.tsx` (lazy `/_design` route inside `if (import.meta.env.DEV)`)
- Test: `apps/web/src/shared/ui/**/*.test.tsx`

**Interfaces:**
- Produces:
  - `Button`: variants `primary | secondary | ghost | destructive | link`, sizes `sm | md | lg` (DESIGN 9.1).
  - `Input` and `Label`.
  - `FormField({ label, description?, error?, children })`. It wires `aria-describedby` and `aria-invalid` onto its single child control (UX-05).
  - `Toaster`.
  - `StatusBadge({ status: "critical" | "attention" | "positive" | "info" | "pending" | "stale" | "incomplete", label: string })`, which always renders the DESIGN 5.3 icon and the label (DS-04).
  - `EmptyState({ icon, message, action })`.
  - `ErrorState({ title, nextStep, correlationId? })`, with a copy button for the correlation ID.
  - `AppShell({ nav, children })`, `Sidebar`, `BottomTabs`, and `PageHeader({ title, actions? })`.
  - `NavItem = { to: string; label: string; icon: LucideIcon; badge?: number }`.
  - `cn(...classes)`.
  - All of the above are exported from `shared/ui/index.ts`.

- [ ] **Step 1: Write the failing tests.**
  - `StatusBadge renders icon and label for every status`.
  - `Button activates with Enter and Space and keeps a visible focus class`.
  - `FormField links error text through aria-describedby and sets aria-invalid`.
  - `ErrorState shows the correlation id with a copy button`.
  - `AppShell renders nav and main landmarks`.
- [ ] **Step 2: Run the tests to see them fail.** Run `pnpm --filter web exec vitest run src/shared/ui`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Generate the shadcn primitives with its CLI, then restyle them with token classes only.
  - `DesignPage` shows every token as a swatch through `var(--token)` and every component above. Its root element carries `data-design-guide`.
- [ ] **Step 4: Run the tests and the production check.** Run `pnpm --filter web exec vitest run && pnpm --filter web build && ! grep -rq "data-design-guide" apps/web/dist`. Expected: tests PASS, and the production bundle has no style guide.
- [ ] **Step 5: Commit.**

```bash
git add apps/web
git commit -m "feat(web): add M0 shared UI components and dev-only style guide"
```

### Task 26: API client wrapper, session store, and sign-out across tabs

**Files:**
- Create: `apps/web/src/shared/api/{client.ts,problem.ts,index.ts}`
- Create: `apps/web/src/shared/stores/{session.ts,reset.ts}`, `apps/web/src/shared/realtime/registry.ts`
- Create: `apps/web/src/features/auth/{signOut.ts,queries.ts}`
- Test: `apps/web/src/shared/api/client.test.ts`, `problem.test.ts`, `apps/web/src/features/auth/signOut.test.ts`

**Interfaces:**
- Consumes: the generated client from `@kanakku/api-client`.
- Produces:
  - `class ApiProblem extends Error` with fields `status`, `code`, `title`, `detail?`, `correlationId?`, `errors: ReadonlyArray<{ loc: ReadonlyArray<string | number>; code: string; message: string }>`, and `retryAfterSeconds?`.
  - `applyProblemToForm<T extends FieldValues>(problem: ApiProblem, setError: UseFormSetError<T>, fields: ReadonlyArray<Path<T>>): boolean`. It maps the last `loc` segment to a field and returns true if any field was set.
  - `configureApiClient(opts: { getCsrfToken: () => string | null }): void`. It sets `credentials: "same-origin"`, adds `X-CSRF-Token` to POST, PUT, PATCH, and DELETE, and turns every non-2xx response into `ApiProblem`. A body that is not a problem becomes code `unexpected`.
  - `useSessionStore` (Zustand, memory only) with `{ csrfToken: string | null; setCsrfToken(t: string | null): void }`.
  - `registerStoreReset(fn: () => void): void` and `resetAllStores(): void`.
  - `registerStream(close: () => void): () => void` and `closeAllStreams(): void`.
  - `SESSION_CHANNEL = "kanakku-session"`.
  - `signOutLocally(queryClient: QueryClient): void`, which closes streams, runs `queryClient.clear()`, and resets stores.
  - `broadcastSignedOut(): void` and `listenForSignOut(onSignedOut: () => void): () => void`.
  - `sessionQueryKey = ["auth", "session"] as const` and `sessionQueryOptions()`.

- [ ] **Step 1: Write the failing tests** (MSW with the generated types):
  - `adds X-CSRF-Token on POST but not on GET`.
  - `turns problem+json into ApiProblem with correlationId and retryAfterSeconds`.
  - `turns a non-problem 500 into ApiProblem code unexpected`.
  - `applyProblemToForm sets field errors and returns false when no field matches`.
  - `signOutLocally clears the query cache, resets stores, and closes streams`.
  - `listenForSignOut fires when another tab broadcasts`: use two `BroadcastChannel` instances in jsdom.
  - `nothing is written to Web Storage`: spy on `Storage.prototype.setItem` across a sign-out cycle and expect zero calls.
- [ ] **Step 2: Run the tests to see them fail.** Run `pnpm --filter web exec vitest run src/shared/api src/features/auth`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `app/providers.tsx`, add a `QueryCache` `onError` handler. When an `ApiProblem` has status 401, it calls `signOutLocally`, then navigates to `/sign-in?redirect=<current path>`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add apps/web
git commit -m "feat(web): add API client wrapper, in-memory session store, and cross-tab sign-out"
```

### Task 27: Sign-in page

**Files:**
- Create: `apps/web/src/routes/auth/signIn.tsx`, `apps/web/src/features/auth/forms.ts`, `apps/web/src/features/auth/components/SignInForm.tsx`, `apps/web/src/shared/navigation/safeRedirect.ts`
- Test: `apps/web/src/features/auth/components/SignInForm.test.tsx`, `apps/web/src/shared/navigation/safeRedirect.test.ts`

**Interfaces:**
- Produces:
  - `signInSchema` (Zod): `login` (1 to 128), `password` (1 to 1024), `mode: "totp" | "recovery"`, `totp_code` (`^\d{6}$` when the mode is totp), and `recovery_code` (at least 12 characters when the mode is recovery).
  - `safeRedirect(raw: unknown): string`. It returns `raw` only if it is a string that starts with `/` and does not start with `//` or `/\`. Otherwise it returns `/`.
  - Route `/sign-in` with search params `{ redirect?: string }`, validated by Zod.

- [ ] **Step 1: Write the failing tests.**

```ts
it.each([["/settings/security", "/settings/security"], ["//evil.com", "/"], ["https://evil.com", "/"], ["/\\evil.com", "/"], [42, "/"]])(
  "safeRedirect(%s) = %s", (raw, out) => expect(safeRedirect(raw)).toBe(out));
```

  `SignInForm` tests (MSW):
  - `labels every field and submits with Enter`.
  - `switches to recovery code and hides the TOTP field`.
  - `shows "Sign-in failed. Check your details and try again." in an alert on 401, keeps login, clears the code`.
  - `shows the wait time on 429`: "Too many attempts. Try again in 4 seconds.".
  - `maps 422 field errors onto fields`.
  - `stores the csrf token in memory and navigates to the safe redirect on success`.
- [ ] **Step 2: Run the tests to see them fail.** Run `pnpm --filter web exec vitest run src/features/auth src/shared/navigation`. Expected: FAIL.
- [ ] **Step 3: Implement** with React Hook Form, `zodResolver`, `FormField`, and the generated sign-in mutation options. There is no optimistic state.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add apps/web
git commit -m "feat(web): add sign-in page with TOTP or recovery code"
```

### Task 28: Authenticated shell and security settings

**Files:**
- Create: `apps/web/src/routes/_authenticated.tsx`, `apps/web/src/routes/today/index.tsx`, `apps/web/src/routes/settings/security.tsx`
- Create: `apps/web/src/features/settings/{queries.ts,components/SessionsTable.tsx,components/StepUpDialog.tsx,components/ChangePasswordForm.tsx,components/RecoveryCodesPanel.tsx,components/TotpEnrolmentPanel.tsx,components/SignOutButton.tsx}`
- Test: one `*.test.tsx` per component

**Interfaces:**
- Consumes: Tasks 25 to 27.
- Produces:
  - The layout route `_authenticated`. Its `beforeLoad` calls `queryClient.ensureQueryData(sessionQueryOptions())`, sets the CSRF token, and on a 401 redirects to `/sign-in?redirect=<href>`.
  - `/`: the Today placeholder. One `EmptyState` with one action that links to `/settings/security`.
  - `/settings/security`.
  - `useStepUp(): { run<T>(action: () => Promise<T>): Promise<T> }`. When an action fails with `step_up_required`, it opens `StepUpDialog`, submits step-up, and runs the action once more.
  - Navigation shows only routes that exist: Today and Settings.

- [ ] **Step 1: Write the failing tests** (MSW):
  - `SessionsTable labels the current session "This device" and revokes others then refetches` (no optimistic removal).
  - `StepUpDialog appears on step_up_required and retries the action once`.
  - `ChangePasswordForm shows the 422 field error under new password`.
  - `RecoveryCodesPanel shows codes once with copy, and they are gone after closing` (they live in component state only).
  - `TotpEnrolmentPanel shows the secret and URI as text and confirms with a code`.
  - `SignOutButton posts sign-out, clears local state, broadcasts, and navigates to /sign-in`.
- [ ] **Step 2: Run the tests to see them fail.** Run `pnpm --filter web exec vitest run src/features/settings`. Expected: FAIL.
- [ ] **Step 3: Implement** with the generated query options and mutations. On success, invalidate `["auth", "sessions"]`.
- [ ] **Step 4: Run the tests to see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.**

```bash
git add apps/web
git commit -m "feat(web): add authenticated shell and security settings page"
```

### Task 29: Images and Caddy

**Files:**
- Create: `infra/images/python-base/Dockerfile`, `infra/images/caddy-web/Dockerfile`, `infra/caddy/Caddyfile`, `infra/caddy/Caddyfile.dev`, `.dockerignore`
- Modify: `Makefile` (add `build`)

**Interfaces:**
- Produces:
  - Image `kanakku/api:<tag>`, from `python-base` with build argument `EXTRA=api`:
    - Builder stage: `uv sync --frozen --no-dev --extra $EXTRA`.
    - Runtime stage: `python:3.14-slim@sha256:<digest>`, user `10001:10001`, `WORKDIR /app`.
    - It copies the virtual environment, `src`, and `alembic` to `/app/alembic`.
    - Default command: `uvicorn --factory kanakku.entrypoints.api:build_app --host 0.0.0.0 --port 8000`.
  - Image `kanakku/caddy-web:<tag>`:
    - A Node stage runs `pnpm install --frozen-lockfile` and `pnpm --filter web build`.
    - The runtime is `caddy:2@sha256:<digest>`, with user `10002`, and `/data` and `/config` owned by `10002`.
    - `/srv` holds `apps/web/dist`.
  - The Caddyfile:
    - Global options: `admin off`, `http_port 8080`, `https_port 8443`, and `auto_https disable_redirects`.
    - Site `{$KANAKKU_HOSTNAME}` with `tls {$KANAKKU_TLS_MODE}`, `request_body { max_size 50MB }`, the Global Constraints headers, and `-Server`.
    - `handle /api/*` reverse-proxies to `api:8000` with `header_up X-Request-ID {http.request.uuid}`.
    - The default handle uses `root * /srv`, `try_files {path} /index.html`, and `file_server`.
    - Site `http://{$KANAKKU_HOSTNAME}` does `redir https://{host}{uri} permanent`.
  - `Caddyfile.dev` is the same, except the default handle reverse-proxies to `web-dev:5173`, and the CSP allows what Vite HMR needs. The header test runs against production only.

- [ ] **Step 1: Write the verification first.** The `make build` target builds both images. Then it runs:
  1. `docker run --rm kanakku/api:dev id -u`, which must print `10001`.
  2. `docker run --rm kanakku/api:dev python -c "import langchain"`, which must fail.
  3. `docker run --rm -e KANAKKU_HOSTNAME=kanakku.localhost -e KANAKKU_TLS_MODE=internal kanakku/caddy-web:dev caddy validate --config /etc/caddy/Caddyfile`, which must pass.
- [ ] **Step 2: Run it to see it fail.** Run `make build`. Expected: FAIL (no Dockerfiles).
- [ ] **Step 3: Implement** the Dockerfiles and Caddyfiles above.
- [ ] **Step 4: Run it to see it pass.** Run `make build`. Expected: all three checks pass.
- [ ] **Step 5: Commit.**

```bash
git add infra/images infra/caddy .dockerignore Makefile
git commit -m "build(infra): add non-root api and caddy-web images with hardened Caddyfile"
```

### Task 30: Compose stack and policy check

**Files:**
- Create: `infra/compose/compose.yaml`, `infra/compose/compose.dev.yaml`, `infra/compose/env/prod.env.example`, `infra/compose/env/dev.env.example`, `infra/scripts/check_compose_policy.py`
- Test: `backend/tests/tooling/test_compose_policy.py`
- Modify: `Makefile` (add `up`, `dev`, `down`, `migrate`, and `lint-infra`. `create-owner` and the maintenance targets use the `migrate` service)

**Interfaces:**
- Produces the core services:
  - `postgres`:
    - Data volume `pgdata`, networks `data`, the role secrets, and the init mount.
    - `cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID]`.
    - Health check `pg_isready`.
    - Command: `postgres -c shared_buffers=1GB -c max_connections=100`.
    - `mem_limit: 2g`.
  - `migrate`:
    - Image `kanakku/api`, command `alembic upgrade head`, network `data`.
    - Secret `pg_kanakku_migrator_password` with target `kanakku_db_password`, and the app key with target `kanakku_app_encryption_key`.
    - `KANAKKU_DB_USER=kanakku_migrator`.
    - `depends_on: postgres: service_healthy`.
    - `restart: "no"`.
  - `api`:
    - Networks `app` and `data`.
    - Secrets `pg_kanakku_api_password` with target `kanakku_db_password`, and the app key.
    - `read_only: true`, with `tmpfs: /tmp`.
    - A health check on `/health/ready` through an inline `python -c` urllib call.
    - `depends_on: migrate: service_completed_successfully`.
    - `mem_limit: 512m`.
  - `caddy`:
    - Networks `edge` and `app`.
    - Ports `${KANAKKU_BIND_ADDRESS}:443:8443` and `${KANAKKU_BIND_ADDRESS}:80:8080`.
    - Volumes `caddy_data` and `caddy_config`.
    - `depends_on: api: service_healthy`.
  - Every service has `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, and a `user`, except `postgres`. Every long-running service has `restart: unless-stopped`.
  - Networks: `edge` is not internal. `app` and `data` are `internal: true`.
  - Secrets are files under `${KANAKKU_SECRETS_DIR}`.
- Produces `prod.env.example` with these values:
  - `KANAKKU_HOSTNAME=kanakku.localhost`
  - `KANAKKU_BIND_ADDRESS=127.0.0.1`
  - `KANAKKU_TLS_MODE=internal`
  - `KANAKKU_SECRETS_DIR=../secrets/prod`
  - `KANAKKU_PUBLIC_ORIGIN=https://kanakku.localhost`
  - `KANAKKU_SESSION_IDLE_MINUTES=30`
  - `KANAKKU_SESSION_ABSOLUTE_HOURS=12`
  - `KANAKKU_ENVIRONMENT=prod`

  `dev.env.example` uses `dev.kanakku.localhost` and `../secrets/dev`.
- Produces `compose.dev.yaml`:
  - A `web-dev` service (a pinned Node image running `pnpm --filter web dev --host`).
  - `caddy` mounts `Caddyfile.dev`.
  - `api` mounts the source and runs `--reload`.
  - It publishes no extra ports beyond `127.0.0.1`.
- Produces the Make targets:
  - `make up` runs `docker compose -p kanakku-prod --env-file infra/compose/env/prod.env -f infra/compose/compose.yaml up -d --wait`.
  - `make dev` runs project `kanakku-dev` with both files.
- Produces `check_policy(config: dict[str, Any]) -> list[str]` in `check_compose_policy.py`, for the JSON from `docker compose config --format json`. The rules:
  1. Only `caddy` has `ports`, and every `host_ip` is `127.0.0.1` or the configured bind address, never empty or `0.0.0.0`.
  2. Every service has `no-new-privileges:true` and `cap_drop == ["ALL"]`, and `cap_add` stays within `ALLOWED_CAPS[service]`.
  3. Every service except `caddy` joins only internal networks.
  4. The `app` and `data` networks are internal.
  5. No `environment` key matching `PASSWORD|SECRET|TOKEN|KEY` holds a literal value.
  6. Images outside `kanakku/` are pinned with `@sha256:`.
  7. Every service has `user` set, except the services in `ROOT_ENTRYPOINT_ALLOWED = {"postgres"}`.
  8. `postgres`, `api`, and `caddy` have health checks.

- [ ] **Step 1: Write the failing tests.** Start from a valid fixture dict, then break one rule per test:
  - `test_policy_rejects_published_port_on_api`
  - `test_policy_rejects_wildcard_bind`
  - `test_policy_rejects_missing_cap_drop`
  - `test_policy_rejects_extra_cap`
  - `test_policy_rejects_service_on_edge`
  - `test_policy_rejects_literal_password_env`
  - `test_policy_rejects_unpinned_third_party_image`
  - `test_policy_rejects_missing_user`
  - `test_policy_accepts_valid_config`
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/tooling/test_compose_policy.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the Compose files and the checker. `make lint-infra` pipes the resolved production and development configs into the checker.
- [ ] **Step 4: Run the tests and the stack.**
  1. Run `cd backend && uv run pytest tests/tooling -v && make lint-infra`.
  2. Run `make setup-secrets ENV=prod && cp -n infra/compose/env/prod.env.example infra/compose/env/prod.env && make build && make up && curl -sk -o /dev/null -w '%{http_code}' https://kanakku.localhost/sign-in`.

  Expected: tests PASS, `lint-infra` reports no violations, and curl prints `200`. `docker ps --format '{{.Ports}}'` shows only `127.0.0.1` bindings.
- [ ] **Step 5: Commit.**

```bash
git add infra/compose infra/scripts/check_compose_policy.py backend/tests/tooling Makefile
git commit -m "build(infra): add core Compose stack with policy check"
```

### Task 31: Security scans and exceptions

**Files:**
- Create: `documents/security-exceptions.md`, `infra/scripts/check_exceptions.py`, `.gitleaks.toml`
- Test: `backend/tests/tooling/test_check_exceptions.py`
- Modify: `Makefile` (add `scan`)

**Interfaces:**
- Produces:
  - `documents/security-exceptions.md`. It holds one Markdown table with the columns `ID | Finding | Owner | Reason | Risk | Expiry`, where expiry is `YYYY-MM-DD`. It starts with no rows.
  - `expired_or_incomplete(markdown: str, today: date) -> list[str]`.
  - `ignored_ids(markdown: str, today: date) -> list[str]`, the unexpired IDs, passed to `pip-audit --ignore-vuln`.
  - `make scan`, which runs in order:
    1. `check_exceptions.py`
    2. `uv export --frozen --no-dev --all-extras --format requirements-txt` piped to `pip-audit -r /dev/stdin --strict` with the ignore list
    3. `pnpm audit --prod --audit-level high`
    4. `bandit -r backend/src -q`
    5. `gitleaks detect --no-banner --redact`
    6. `trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1` for both images
    7. A licence check that fails on any AGPL licence in `pip-licenses --from=mixed --format=json` (production extras) or `pnpm licenses list --prod --json`

- [ ] **Step 1: Write the failing tests.**
  - `test_expired_row_is_reported`
  - `test_missing_owner_is_reported`
  - `test_future_row_is_ignored_for_pip_audit`
  - `test_empty_table_passes`
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/tooling/test_check_exceptions.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `.gitleaks.toml`, allowlist `backend/tests/fixtures/` and RFC test vectors by path only.
- [ ] **Step 4: Run the tests and the scan.** Run `cd backend && uv run pytest tests/tooling -v && make build && make scan`. Expected: PASS. Fix any finding, or record it as an exception with an owner and expiry.
- [ ] **Step 5: Commit.**

```bash
git add documents/security-exceptions.md infra/scripts/check_exceptions.py .gitleaks.toml backend/tests/tooling Makefile
git commit -m "ci: add dependency, static, secret, image, and licence scans"
```

### Task 32: End-to-end tests

**Files:**
- Create: `apps/web/playwright.config.ts`, `apps/web/e2e/fixtures.ts`, `apps/web/e2e/auth.spec.ts`, `apps/web/e2e/headers.spec.ts`, `apps/web/e2e/a11y.spec.ts`, `apps/web/e2e/design.spec.ts`, `infra/compose/compose.e2e.yaml`, `infra/compose/env/e2e.env.example`
- Modify: `Makefile` (add `test-e2e`)

**Interfaces:**
- Consumes:
  - `kanakku-cli create-owner --password-stdin --output json`. The global setup captures `totp_secret` and `recovery_codes`.
  - The `otpauth` dev dependency, which computes codes in tests.
- Produces Playwright projects:
  - `stack`: base URL `https://e2e.kanakku.localhost:9443`, with `ignoreHTTPSErrors` because the local CA is used only in tests.
  - `design`: the Vite dev server on `http://127.0.0.1:5173`, for `/_design`.
- Produces `make test-e2e`, which runs in order:
  1. `setup-secrets ENV=test`
  2. `build`
  3. Compose project `kanakku-e2e` (`compose.yaml` plus `compose.e2e.yaml`) `up --wait`
  4. Playwright
  5. `down -v`, always

- [ ] **Step 1: Write the tests.**
  - `auth.spec.ts`:
    - `sign-in with TOTP reaches Today`
    - `wrong code shows the generic failure and sets no cookie`
    - `revoke all others signs out the second browser on its next navigation` (ACC-03)
    - `sign-out in one tab clears the other`: two pages in one context. Sign out in page 1. Page 2 shows `/sign-in` within 2 seconds without a reload, and the sessions table is gone.
    - `recovery code sign-in revokes other sessions`
    - `nothing is stored in Web Storage after sign-in`: `localStorage.length` and `sessionStorage.length` are both 0.
  - `headers.spec.ts`:
    - `/` and `/api/v1/auth/session` carry the exact Global Constraints header values.
    - `http://` redirects to `https://` (SEC-02).
  - `a11y.spec.ts`: axe with tags `wcag2a`, `wcag2aa`, `wcag21aa`, and `wcag22aa` reports no violations on `/sign-in`, `/`, and `/settings/security`.
  - `design.spec.ts`:
    - Screenshots of `/_design` at 1,440 and 390 pixels wide.
    - axe on `/_design`.
    - The same page with `reducedMotion: "reduce"` and `forcedColors: "active"` has no axe violations.
- [ ] **Step 2: Run them.** Run `make test-e2e`. Expected: PASS. Commit the first screenshots as baselines after reviewing them against DESIGN.md.
- [ ] **Step 3: Commit.**

```bash
git add apps/web/playwright.config.ts apps/web/e2e infra/compose/compose.e2e.yaml infra/compose/env/e2e.env.example Makefile pnpm-lock.yaml
git commit -m "test(e2e): add sign-in, revocation, cross-tab sign-out, header, and axe tests"
```

### Task 33: make ci, CI workflow, AT report, README, and runbook

**Files:**
- Create: `backend/tests/plugins/__init__.py`, `backend/tests/plugins/acceptance.py`, `backend/tests/acceptance_map.toml`, `infra/scripts/at_report.py`, `.github/workflows/ci.yml`, `documents/runbooks/deploy-phase1.md`
- Create: empty `backend/tests/{property,ai_eval,recovery,perf}/__init__.py`
- Test: `backend/tests/tooling/test_at_report.py`
- Modify: `Makefile` (add `ci`, `test-at`, `test-property`, `test-ai`, `test-recovery`, and `test-perf`), `README.md`, `CLAUDE.md` (Commands section)

**Interfaces:**
- Produces:
  - The pytest plugin registers marker `at(id)` and option `--at <ID>`, which keeps only tests carrying that ID. Enable it with `-p tests.plugins.acceptance` in `addopts`.
  - `acceptance_map.toml`:
    - `completed = ["M0"]`.
    - `[scenarios]` maps `AT-01` through `AT-52` to milestones, exactly as in DELIVERY Appendix B.
  - `missing_scenarios(map_: dict, tagged: set[str]) -> list[str]` in `at_report.py`. It returns the AT IDs whose milestone is in `completed` and that have no tagged test. The tagged set combines `pytest --collect-only -q -p tests.plugins.acceptance --at-list` output with `@AT-\d+` matches in `apps/web/e2e/**/*.spec.ts`.
  - `make ci` runs, in ARCHITECTURE 15 order:
    1. `check-gitignore`, `lint`, and `lint-infra`
    2. `typecheck`
    3. `boundaries`
    4. `test-unit` and `test-property`
    5. `test-contract`
    6. `test-int`
    7. `scan`
    8. `build`
    9. `test-e2e`
    10. `at_report.py`
  - `make test-at ID=AT-07` runs `pytest --at $(ID)` and `playwright test --grep @$(ID)`, and accepts "no tests" from either side.
  - `test-property`, `test-ai`, `test-recovery`, and `test-perf` run their folders and accept exit code 5 until their milestones add tests.
  - The CI workflow (on push to `dev` and `main`, and on pull requests) has four jobs: `checks` (steps 1 to 5), `integration` (step 6), `security` (step 7, with the gitleaks and trivy binaries), and `e2e` (steps 8 to 10). Actions are pinned by commit SHA. Set up Python with `astral-sh/setup-uv` and Node with `actions/setup-node` and pnpm.

- [ ] **Step 1: Write the failing tests.**
  - `test_missing_scenarios_only_for_completed_milestones`: with `completed = ["M1"]` and `AT-01` tagged, it returns the other M1 IDs and no M2 IDs.
  - `test_map_covers_all_52_scenarios`: the `acceptance_map.toml` keys are exactly `AT-01` through `AT-52`.
- [ ] **Step 2: Run the tests to see them fail.** Run `cd backend && uv run pytest tests/tooling/test_at_report.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the plugin, the map, the report, the Makefile targets, and the workflow.
  - `README.md` covers:
    - prerequisites: Docker with Compose, uv, Node LTS, and pnpm
    - `make setup-secrets ENV=prod`, copying `prod.env.example`, `make build`, `make up`, and `make create-owner LOGIN=<name>`
    - trusting the Caddy local CA, by copying `/data/caddy/pki/authorities/local/root.crt` out of the `caddy` container
    - the development loop (`make dev`) and the test commands
  - `deploy-phase1.md` covers:
    - the SECURITY 6 Phase 1 checklist
    - keeping an offline copy of `app_encryption_key`
    - how to upgrade (rebuild, then `make up`, which runs `migrate` first)
    - the CMP-09 statement that a single Compose host has no high availability, and that recovery depends on backups, which arrive in M1
  - `CLAUDE.md`: replace the "Commands" section with the real `make` targets.
- [ ] **Step 4: Run the tests and the full gate.** Run `cd backend && uv run pytest tests/tooling -v && make ci`. Expected: PASS end to end.
- [ ] **Step 5: Commit.**

```bash
git add backend/tests infra/scripts/at_report.py .github/workflows/ci.yml documents/runbooks/deploy-phase1.md README.md CLAUDE.md Makefile
git commit -m "ci: add make ci, CI workflow, acceptance coverage report, and setup docs"
```

### Task 34: M0 exit gate check

**Files:**
- Modify: `documents/DELIVERY.md` (record the M0 result in a short "Status" line under Section 5)

- [ ] **Step 1: Prove it on a clean host.** Clone the branch into an empty directory. Run `make setup-secrets ENV=prod`, copy `prod.env.example` to `prod.env`, then run `make build && make up && make create-owner LOGIN=owner`. Expected: every service is `healthy`. `docker ps` shows only `127.0.0.1:443` and `127.0.0.1:80` published.
- [ ] **Step 2: Sign in by hand.** Open `https://kanakku.localhost`, trust the local CA, and sign in with the password and an authenticator code. Expected: the Today placeholder loads. The security page lists one session marked "This device".
- [ ] **Step 3: Confirm the gate list in DELIVERY Section 5.** Run `make ci`. Expected: PASS. The CI run on the pushed branch is green.
- [ ] **Step 4: Record the result and commit.**

```bash
git add documents/DELIVERY.md
git commit -m "docs: record M0 foundation gate result"
```
