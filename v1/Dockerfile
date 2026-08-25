FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY altcoin_scanner ./altcoin_scanner

CMD ["python", "-m", "altcoin_scanner.futures_backfill", "--all", "--forward"]
