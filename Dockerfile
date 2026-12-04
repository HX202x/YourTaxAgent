FROM node:22-bookworm-slim AS frontend
WORKDIR /app
COPY package.json vite.config.js ./
RUN npm install --no-audit --no-fund
COPY frontend ./frontend
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py .
COPY taxapp ./taxapp
COPY --from=frontend /app/web ./web
RUN python manage.py collectstatic --noinput
CMD ["sh", "-c", "python manage.py migrate --noinput && if [ \"$DEMO_MODE\" = 1 ]; then python manage.py seed_demo || exit 1; fi && exec gunicorn taxapp.wsgi:application --bind 0.0.0.0:${PORT:-8000} --threads 4"]
