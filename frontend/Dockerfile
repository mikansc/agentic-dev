# Builds the SPA and serves it with Caddy, which also reverse-proxies the backend.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Empty VITE_API_URL: the app calls the same origin it is served from.
ENV VITE_API_URL=""
RUN npm run build

FROM caddy:2.10-alpine
COPY --from=build /app/dist /srv
