# Frontend image. Stages:
#   deps    - all dependencies from the frozen lockfile
#   dev     - source + `next dev` (docker-compose.dev.yml mounts the source over it)
#   test    - source + `vitest run` (docker-compose.test.yml)
#   build   - production build; NEXT_PUBLIC_API_URL is inlined here
#   ops     - the operations console (frontend/ops), for staff
#   runtime - the server and the files it reads, runs as `node` (default target)
# Every stage that runs project code runs as the image's `node` user (uid 1000), never as root.

FROM node:24-slim@sha256:a5f4366e834695d5f363b920c104953a535d3a9864d1bdf74566a0ebe01daee5 AS base

ENV NEXT_TELEMETRY_DISABLED=1
# Same pnpm version as `packageManager` in package.json.
RUN npm install --global pnpm@12.29.0 && npm cache clean --force
WORKDIR /app


FROM base AS deps

# 1000 = the image's node user
RUN chown 1000:1000 /app
USER 1000
COPY --chown=1000:1000 package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile


FROM deps AS dev

COPY --chown=1000:1000 . .
RUN mkdir -p /app/.next
EXPOSE 3000
CMD ["pnpm", "dev", "--hostname", "0.0.0.0"]


FROM deps AS test

COPY --chown=1000:1000 . .
CMD ["pnpm", "test"]


FROM deps AS build

COPY --chown=1000:1000 . .
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}
RUN NEXT_OUTPUT=standalone pnpm build


# The operations console: an image of its own, so that neither application holds the other's pages.
FROM deps AS ops-build

COPY --chown=1000:1000 . .
RUN NEXT_OUTPUT=standalone pnpm build:ops


# Next.js traces which files its server reads; everything else of node_modules stays behind. The
# server needs no package manager and no compiler, so it starts from the plain image of Node.
FROM node:24-slim@sha256:a5f4366e834695d5f363b920c104953a535d3a9864d1bdf74566a0ebe01daee5 AS server

ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0
WORKDIR /app


FROM server AS ops

COPY --from=ops-build --chown=1000:1000 /app/ops/.next/standalone ./
COPY --from=ops-build /app/ops/.next/static ./ops/.next/static

ENV PORT=3000
EXPOSE 3000
USER 1000
CMD ["node", "ops/server.js"]


FROM server AS runtime

COPY --from=build --chown=1000:1000 /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public

ENV PORT=3000
EXPOSE 3000
USER 1000
CMD ["node", "server.js"]
