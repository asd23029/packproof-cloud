# Tests run first: an image is only produced when every figure and permission rule still holds.
FROM node:22-alpine AS test
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm test && touch /tests-passed

FROM nginxinc/nginx-unprivileged:stable-alpine
ENV PORT=8080 SUPABASE_URL= SUPABASE_ANON_KEY=
COPY --from=test /tests-passed /tests-passed
COPY deploy/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY web /usr/share/nginx/html
EXPOSE 8080
