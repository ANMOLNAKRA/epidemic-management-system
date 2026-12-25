FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 APP_ENV=production
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home appuser
COPY epidemic_management/__init__.py epidemic_management/analytics.py epidemic_management/auth.py \
     epidemic_management/database.py epidemic_management/inventory.py epidemic_management/outbreaks.py \
     epidemic_management/patients.py epidemic_management/validation.py ./epidemic_management/
COPY epidemic_management/templates ./epidemic_management/templates
COPY epidemic_management/static ./epidemic_management/static
COPY epidemic_management/sql ./epidemic_management/sql
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/healthz', timeout=3)"
CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 4 --access-logfile - --error-logfile - --bind 0.0.0.0:$PORT 'epidemic_management:create_app()'"]
