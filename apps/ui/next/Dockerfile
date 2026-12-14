FROM node:24-bookworm-slim AS build
WORKDIR /workspace
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm install --global corepack@0.37.0 && corepack enable

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/ui/next/package.json apps/ui/next/package.json
COPY packages/api-client/package.json packages/api-client/package.json
COPY packages/design-tokens/package.json packages/design-tokens/package.json
RUN pnpm --filter @workbench/next... install --frozen-lockfile

COPY apps/ui/next apps/ui/next
COPY packages packages
RUN mkdir -p apps/ui/next/public && WORKBENCH_STANDALONE=1 pnpm --filter @workbench/next build

FROM node:24-bookworm-slim AS runtime
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /app
COPY --from=build --chown=node:node /workspace/apps/ui/next/.next/standalone ./
COPY --from=build --chown=node:node /workspace/apps/ui/next/.next/static ./apps/ui/next/.next/static
COPY --from=build --chown=node:node /workspace/apps/ui/next/public ./apps/ui/next/public
USER node
EXPOSE 3000
CMD ["node", "apps/ui/next/server.js"]
