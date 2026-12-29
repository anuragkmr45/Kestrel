FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS node
ENV NEXT_TELEMETRY_DISABLED=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
WORKDIR /app

FROM node AS deps
COPY apps/web/.npmrc apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

FROM deps AS source
COPY apps/web/ .
COPY deploy/docker/web/server.mjs ./

FROM source AS development
ENV KESTREL_HOT_RELOAD=1
RUN node scripts/validators.cjs && mkdir -p .next && chown node:node .next \
    && ln -s .next/next-env.d.ts next-env.d.ts && ln -s .next/AGENTS.md AGENTS.md
USER node
CMD ["node", "server.mjs", "development"]

FROM source AS build
ENV KESTREL_WEB_EXPORT=1
RUN npm run typecheck && npm run build

FROM node AS runtime
COPY --from=build /app/out ./out
COPY deploy/docker/web/server.mjs ./
USER node
CMD ["node", "server.mjs"]
