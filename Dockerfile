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
RUN python -m pip install --no-cache-dir --upgrade --force-reinstall pip "setuptools>=84.1.0" wheel \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && (find /usr/local/lib/python3.11/ensurepip /usr/share/python-wheels -name "setuptools*.whl" -delete 2>/dev/null || true) \
    && python -c "import setuptools; v = tuple(int(x) for x in setuptools.__version__.split('.')[:3]); print('Verified setuptools:', setuptools.__version__); assert v >= (84, 1, 0), f'setuptools too old: {setuptools.__version__}'" \
    && sh -c 'found=$(find / -xdev \( -name "setuptools-70*" -o -name "setuptools-6*" \) 2>/dev/null); if [ -n "$found" ]; then echo "Stale setuptools found:"; echo "$found"; exit 1; fi'

COPY . .

RUN (getent group 100 >/dev/null || groupadd -g 100 users) \
    && useradd -m -u 1000 -g 100 -s /bin/bash appuser \
    && mkdir -p /data /data/uploads /data/temp /app/logs /music \
    && chown -R 1000:100 /app /data /music

USER 1000:100

EXPOSE 9444

CMD ["python", "app.py"]
