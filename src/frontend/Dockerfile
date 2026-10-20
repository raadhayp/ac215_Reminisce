# frontend: build the React app with Node, serve it with nginx.
FROM node:22.17-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.29-alpine
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
# Only substitute our variable, so nginx's own $host etc. are left alone.
ENV NGINX_ENVSUBST_FILTER=API_UPSTREAM
EXPOSE 80
