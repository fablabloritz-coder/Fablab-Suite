FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TRUSTED_PROXIES=172.16.0.0/12

WORKDIR /app

RUN addgroup --system app && adduser --system --ingroup app app \
    && apt-get update && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

COPY --from=fabsuite constraints.txt /constraints.txt
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

RUN mkdir -p /data/uploads \
    && chown -R app:app /app /data

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV PORT=5590
ENV DB_PATH=/data/fabinventory.db
ENV UPLOAD_FOLDER=/data/uploads

EXPOSE 5590

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "from urllib.request import urlopen; urlopen('http://localhost:5590/api/fabsuite/health', timeout=5)" || exit 1

ENTRYPOINT ["/entrypoint.sh"]

# Meme serveur de production que les autres applications de la suite.
# waitress 3 efface les X-Forwarded-* de tout client non fiable : sans cette
# option, le cookie de session reste non Secure derriere Caddy. Le reseau de
# confiance est TRUSTED_PROXIES (gate CIDR dans fabsuite_core.auth).
CMD ["waitress-serve", "--listen=0.0.0.0:5590", \
     "--no-clear-untrusted-proxy-headers", "app:app"]
