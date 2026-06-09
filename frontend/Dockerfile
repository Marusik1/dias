FROM node:20-slim AS build

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . ./
RUN npm run build

FROM nginx:1.27-alpine

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

ENV VITE_API_URL=""

CMD ["/bin/sh", "-c", "echo \"window.__APP_CONFIG__={API_URL:'${VITE_API_URL}'};\" > /usr/share/nginx/html/env.js && nginx -g 'daemon off;'"]
