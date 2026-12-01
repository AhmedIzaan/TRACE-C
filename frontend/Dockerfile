# Production image of the frontend (used by deploy/aws). The API address is baked in at build time: "/api-proxy" is the same-origin path the reverse proxy sends to the API.
FROM node:24-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG NEXT_PUBLIC_API_URL=/api-proxy
ARG NEXT_PUBLIC_S3_UPLOAD_URL=http://localhost
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL NEXT_PUBLIC_S3_UPLOAD_URL=$NEXT_PUBLIC_S3_UPLOAD_URL NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=1536
RUN npm run build

FROM node:24-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app ./
CMD ["npx", "next", "start", "-p", "3000"]
