# Root Dockerfile. It exists because Render reads the repository root first: without a Dockerfile
# here the service is auto-detected as Python, Render runs `pip install -r requirements.txt`, and
# the deploy dies on a file this project deliberately does not have (zero third-party packages).
#
# The real build lives in aurora_v2/Dockerfile; this one only copies that tree into place.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    AURORA_DB=/data/aurora.db \
    PORT=8000

WORKDIR /app
COPY aurora_v2/aurora ./aurora
COPY aurora_v2/site ./site
COPY aurora_v2/scripts ./scripts
COPY aurora_v2/docs ./docs
COPY aurora_v2/journal ./journal

RUN useradd --create-home --uid 10001 aurora && mkdir -p /data && chown -R aurora:aurora /data
USER aurora
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=3).status==200 else 1)"

CMD ["python3", "-m", "aurora.web.server"]
