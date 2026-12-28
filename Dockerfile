FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY wrestling_provider/ ./wrestling_provider/
COPY wsgi.py .

RUN useradd --create-home --uid 1000 wrestling \
 && mkdir /data && chown wrestling:wrestling /data
# Only used when WRESTLING_CACHE_FILE points here (/data/cache.db). Owned by
# wrestling so a named volume mounted on it is writable without a chown.
USER wrestling

# 8084, so this can run alongside providers on 8080 to 8083.
EXPOSE 8084

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8084/health',timeout=3).status==200 else 1)"

# One worker, many threads - deliberately.
#
# The cache, the queue of seasons being read and the pause between requests
# all live in process memory. A second worker would be a second reader
# asking the same small sites at the same time, each thinking it is being
# polite.
CMD ["gunicorn", "--bind", "0.0.0.0:8084", "--workers", "1", "--threads", "8", \
     "--access-logfile", "-", "wsgi:app"]
