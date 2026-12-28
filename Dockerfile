FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    HOME=/home/appuser

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip "setuptools>=84.1.0" wheel \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

RUN (getent group 100 >/dev/null || groupadd -g 100 users) \
    && useradd -m -u 1000 -g 100 -s /bin/bash appuser \
    && mkdir -p /data /data/uploads /data/temp /app/logs /music \
    && chown -R 1000:100 /app /data /music

USER 1000:100

EXPOSE 9444

CMD ["python", "app.py"]
