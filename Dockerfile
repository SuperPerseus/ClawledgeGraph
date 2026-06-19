FROM python:3.11-slim AS backend

WORKDIR /app

COPY requirement.txt .
RUN pip install --no-cache-dir -r requirement.txt

COPY src/ ./src/

# ---- 前端构建 ----
FROM node:20-slim AS frontend

WORKDIR /app/client

COPY client/package.json client/package-lock.json* ./
RUN npm install

COPY client/ ./
RUN npm run build

# ---- 最终镜像 ----
FROM python:3.11-slim

WORKDIR /app

COPY --from=backend /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=backend /usr/local/bin /usr/local/bin
COPY --from=backend /app/src ./src

COPY --from=frontend /app/client/dist ./client/dist

EXPOSE 8081

CMD ["python", "src/main.py", "--host", "0.0.0.0", "--port", "8081"]
