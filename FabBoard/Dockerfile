FROM python:3.15-slim

LABEL maintainer="Fablab Loritz"
LABEL description="FabBoard - Dashboard TV pour Fablab"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FLASK_DEBUG=0 \
    TRUSTED_PROXIES=172.16.0.0/12

WORKDIR /app

RUN addgroup --system app && adduser --system --ingroup app app \
    && apt-get update && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

COPY --from=fabsuite constraints.txt /constraints.txt
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

COPY . /app

RUN mkdir -p /app/data /app/static/uploads \
    && chown -R app:app /app

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 5580

ENTRYPOINT ["/entrypoint.sh"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5580/')" || exit 1

# waitress 3 efface les X-Forwarded-* de tout client non fiable : sans cette
# option, le cookie de session reste non Secure derriere Caddy. Le reseau de
# confiance est TRUSTED_PROXIES (gate CIDR dans fabsuite_core.auth).
CMD ["waitress-serve", "--listen=0.0.0.0:5580", \
     "--no-clear-untrusted-proxy-headers", "app:app"]
