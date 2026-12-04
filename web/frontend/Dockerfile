FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
EXPOSE 5173
# dev server with the /api proxy to the backend container
CMD ["npx", "vite", "--host", "0.0.0.0", "--port", "5173"]
