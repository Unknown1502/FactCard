FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY services/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/api/app ./app
COPY fixtures /srv/fixtures
RUN useradd --create-home --uid 10001 factcard && mkdir -p /srv/data && chown -R factcard /srv/data
USER factcard
ENV DATABASE_URL=sqlite:////srv/data/factcard.db FIXTURES_DIR=/srv/fixtures
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health',timeout=2)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
