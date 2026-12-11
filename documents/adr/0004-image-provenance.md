# ADR 0004: Never pull a `kanakku/` image

| **Item** | **Value**                                                                |
|----------|--------------------------------------------------------------------------|
| Status   | Accepted                                                                 |
| Date     | 11 December 2026                                                         |
| Decided  | The architect, during M0 (AD-37). The owner can override it.             |
| Rules    | SR-10 (secrets), SR-29 (supply chain), SR-30 (Compose policy test)       |

## Context

`make build` builds two local images, `kanakku/api` and `kanakku/caddy-web`. The names look like a Docker Hub path, but the project does not own the `kanakku` namespace there. Compose's default `pull_policy` is `missing`. If a developer runs `make up` before `make build`, or builds a different tag, Compose does not find the image locally and pulls `docker.io/kanakku/api` from a registry that the project does not control.

The `migrate` service then mounts the `kanakku_migrator` password and the app encryption key into that image, and `api` mounts the API password and the key. Anyone who owns the name could read all of them. The Task 30 review found this. The first policy rule exempted `kanakku/` images from the digest pin because `make build` always builds them, and that assumption does not hold.

## Decision

1. Every service whose image starts with `kanakku/` sets `pull_policy: never` in `infra/compose/compose.yaml`: `migrate`, `api` and `caddy`. `compose.dev.yaml` adds no `kanakku/` image, so the development stack inherits it. Its `web-dev` service uses a `node` image pinned by digest. Compose then stops with "No such image" when the tag is missing and never contacts a registry.
2. Rule 6 of `infra/scripts/check_compose_policy.py` enforces it. A `kanakku/` image without `pull_policy: never` is a violation that names the service. Every other image must still be pinned with `@sha256:<digest>`. `make lint-infra` runs the rule on the resolved production, development and end-to-end configs, and `make ci` runs `make lint-infra`. `make up` and `make dev` run the same policy check on the config of the real env file before they start the stack.
3. The images come only from `make build` (tag `IMAGE_TAG`, default `dev`). `make up` and `make dev` run the images that the build tagged. A fresh clone must run `make build` first, and the README and the runbook say so.

## Consequences

- A missing local image is an immediate, clear failure instead of a silent pull.
- A new service with a `kanakku/` image needs the line, or `make lint-infra` fails. The same holds for `compose.test.yaml`, which has no `kanakku/` image today. `make lint-infra` does not read that file, so a future image there would go unchecked until the rule covers it.
- The policy test `backend/tests/tooling/test_compose_policy.py` pins the rule: `test_policy_rejects_kanakku_image_without_pull_never` removes the line, or sets `missing`, `always` or `build`, on each of the three services, and expects exactly one violation.
- The rule checks the name prefix only. A look-alike prefix such as `kanakku-evil/` still needs a digest pin.
- Every other image in the compose files is pinned by digest (the same rule), so a pull of those is reproducible.
- The `apk upgrade` layer in `infra/images/caddy-web/Dockerfile` is not reproducible from the pinned digest. It installs the Alpine security patches that are newer than the pinned base image. The set of patches changes over time, so two builds on different days can differ. The digest still fixes the base layer, and `make scan` checks the result.

## Options considered

| Option | Why not |
|--------|---------|
| Keep the default `pull_policy: missing` and rely on `make build` | A person can skip the build. The failure mode hands secrets to a stranger's image. |
| Pull from a registry namespace that we own | We have no registry, and a registry adds an account, credentials and an attack surface that a single-laptop Phase 1 does not need. |
| Pin the local images by digest | A local build has a new digest on every build, and the digest is not known before the build. The pin would have to be rewritten each time. |
| `pull_policy: build` with a `build:` section in the compose file | The compose file would then run builds of its own, outside the checks that `make build` runs after each image (non-root user, no AI libraries, no `pip`, capability checks). |
| Rename the images to a namespace that does not exist on Docker Hub | A name that is free today can be taken tomorrow. `pull_policy: never` removes the pull altogether. |
