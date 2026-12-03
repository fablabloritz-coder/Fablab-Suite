FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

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
CMD ["waitress-serve", "--listen=0.0.0.0:5590", "app:app"]
