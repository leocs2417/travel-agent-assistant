FROM node:22-bookworm-slim AS dependencies

WORKDIR /app/frontend
RUN corepack enable
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
FROM dependencies AS development
ENV NEXT_TELEMETRY_DISABLED=1
CMD ["sh", "-ec", "pnpm install --frozen-lockfile && exec pnpm exec next dev --hostname 0.0.0.0"]

FROM dependencies AS builder
COPY . .
COPY --from=city_data cities.json /app/backend/app/domain/data/cities.json

ARG NEXT_PUBLIC_AMAP_JS_API_KEY
ENV NEXT_PUBLIC_AMAP_JS_API_KEY=$NEXT_PUBLIC_AMAP_JS_API_KEY \
    BACKEND_ORIGIN=http://backend:8000 \
    TRAVEL_NEXT_STANDALONE=1 \
    NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

FROM node:22-bookworm-slim AS runner

WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=builder --chown=node:node /app/frontend/.next/standalone ./
COPY --from=builder --chown=node:node /app/frontend/.next/static ./.next/static
COPY --from=builder --chown=node:node /app/frontend/public ./public

USER node
EXPOSE 3000
CMD ["node", "server.js"]
