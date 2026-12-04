# AURORA client server. Standard library only: the image has no third-party package to pin,
# patch or trust. Build: docker build -t aurora .   Run: docker run -p 8000:8000 aurora
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    AURORA_DB=/data/aurora.db \
    PORT=8000

WORKDIR /app
COPY aurora ./aurora
COPY site ./site
COPY scripts ./scripts
COPY docs ./docs

# A non-root user cannot rewrite the code it is running, and the data volume is the only
# writable path. A leaked process should not be able to alter the audited router.
RUN useradd --create-home --uid 10001 aurora && mkdir -p /data && chown -R aurora:aurora /data
USER aurora
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=3).status==200 else 1)"

CMD ["python3", "-m", "aurora.web.server"]
