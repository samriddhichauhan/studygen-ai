# StudyGen web app: the Vite build served by nginx.
#   docker build -t studygen-web --build-arg VITE_API_URL=https://api.example.com .
# VITE_API_URL is compiled into the app, so set it at build time.

FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html vite.config.js postcss.config.js tailwind.config.js eslint.config.js ./
COPY public ./public
COPY src ./src
ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM nginx:1.27-alpine
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
