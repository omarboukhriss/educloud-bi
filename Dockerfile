# Stage 1 — build the React frontend (flat layout: public/ + src/)
FROM node:22-alpine AS web
WORKDIR /web
COPY package.json package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY public/ ./public/
COPY src/ ./src/
COPY build.mjs ./
RUN npm run build

# Stage 2 — Flask API serving the built SPA
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 APP_ENV=production PORT=5000 \
    FRONTEND_DIST=/app/dist TRUST_PROXY=true
WORKDIR /app
COPY requirements.txt requirements-prod.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt
COPY app/ ./app/
COPY manage.py seed.py ./
COPY --from=web /web/dist ./dist
RUN useradd -m app && chown -R app /app
USER app
EXPOSE 5000
HEALTHCHECK CMD python -c "import urllib.request,os;urllib.request.urlopen('http://localhost:'+os.environ.get('PORT','5000')+'/api/health')"
CMD ["sh", "-c", "python manage.py init-db && python manage.py seed --if-empty && gunicorn -b 0.0.0.0:${PORT} -w 2 --access-logfile - 'app:create_app()'"]
