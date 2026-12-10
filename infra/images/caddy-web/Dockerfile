# Edge image (ARCHITECTURE 4.2 and 11.7): Caddy plus the built web bundle. The web app has no
# runtime server, so there is no Node in the final image.
#
#   docker build -f infra/images/caddy-web/Dockerfile -t kanakku/caddy-web:dev .
#
# Build from the repository root, so .dockerignore applies. Base images are pinned by digest
# (SR-29). Digests were resolved on 2026-12-10 with `docker buildx imagetools inspect`. To move
# to a newer base, resolve the new digest, rebuild, run `make build`, and scan the image.

# --- Web build ---
# The Node version is the one in .node-version (24.15.0). This stage is discarded.
FROM node:24.15.0-slim@sha256:4e6b70dd6cbfc88c8157ba19aa3d9f9cce6ba4703576d55459e45efcbc9c5f5d AS web-build

# Corepack installs the pnpm release named in package.json "packageManager", and checks the
# sha512 recorded there.
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
    CI=true

WORKDIR /repo
RUN corepack enable

# Dependencies first, so this layer is reused until a manifest or the lockfile changes.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json ./apps/web/package.json
RUN pnpm install --frozen-lockfile

COPY apps/web ./apps/web
RUN pnpm --filter web build

# --- Runtime ---
FROM caddy:2@sha256:05d7be1eb161002c57802c6e55758fb833decec4de0ad085a91306d42c7dba41 AS runtime

COPY --chmod=0644 infra/caddy/Caddyfile /etc/caddy/Caddyfile
# The bundle stays owned by root, so the Caddy user cannot change it.
COPY --from=web-build --chmod=a+rX,go-w /repo/apps/web/dist /srv

# Caddy keeps its certificates in /data. /config is used only when persist_config is on, and the
# Caddyfile turns that off. The upstream caddy:2 declares no VOLUME, so mount named volumes on
# both paths; a named volume copies this ownership when it is first created.
RUN chown -R 10002:10002 /data /config

# The upstream image gives /usr/bin/caddy a file capability (cap_net_bind_service). Caddy listens
# only on 8080 and 8443, so it does not need it. Today the capability is permitted-only (=p), so
# the exec still works with cap_drop ALL. If a later base adds the effective bit (+ep), the kernel
# refuses to exec the binary when the bounding set lacks the capability, and the stack cannot
# start. Remove it either way. `make build` fails if getcap still prints anything. `|| true`
# covers a base image that already has no capability, because setcap -r then reports an error.
RUN setcap -r /usr/bin/caddy || true

USER 10002:10002
