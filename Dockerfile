# Tests run first: an image is only produced when every figure and permission rule still holds.
FROM ubuntu:24.04 AS build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates clang curl git lld && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY deploy/build.sh deploy/
COPY blood blood
COPY web web
RUN deploy/build.sh test-site web bridge site

FROM node:22-alpine AS test
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
COPY --from=build /app/blood/target/bridge.wasm blood/target/
RUN npm run test:node && touch /tests-passed

FROM gcr.io/distroless/base-nossl-debian13:nonroot
ENV PORT=8080 SUPABASE_URL= SUPABASE_ANON_KEY=
COPY --from=test /tests-passed /tests-passed
COPY --from=build /app/blood/target/site /site
COPY --from=build /app/web /web
EXPOSE 8080
ENTRYPOINT ["/site"]
CMD ["serve", "/web"]
