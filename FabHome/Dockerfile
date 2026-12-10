FROM python:3.15-slim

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
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN mkdir -p data static/icons \
    && chown -R app:app /app

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "from urllib.request import urlopen; urlopen('http://localhost:3000/', timeout=5)" || exit 1

ENTRYPOINT ["/entrypoint.sh"]

# waitress 3 efface les en-tetes X-Forwarded-* de tout client non fiable :
# derriere Caddy, le cookie de session ne passerait jamais en Secure.
# --no-clear-untrusted-proxy-headers les conserve ; c'est fabsuite_core.auth
# qui fait confiance au proxy, et seulement depuis les reseaux listes dans
# TRUSTED_PROXIES (gate CIDR, jamais de joker « * »).
CMD ["python", "-m", "waitress", "--host=0.0.0.0", "--port=3000", \
     "--no-clear-untrusted-proxy-headers", "app:app"]
