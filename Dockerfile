FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip "setuptools>=84.1.0" wheel \
    && python -m pip install --no-cache-dir -r requirements.txt

FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    HOME=/home/appuser \
    PATH="/opt/venv/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /usr/local/lib/python3.11/ensurepip \
              /usr/local/lib/python3.11/site-packages/setuptools* \
              /usr/local/lib/python3.11/site-packages/pkg_resources* \
              /usr/local/lib/python3.11/site-packages/pip* \
              /usr/local/lib/python3.11/site-packages/wheel* \
              /usr/share/python-wheels

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY . .

RUN python -c "import setuptools; v = tuple(int(x) for x in setuptools.__version__.split('.')[:3]); print('Verified setuptools:', setuptools.__version__); assert v >= (84, 1, 0), f'setuptools too old: {setuptools.__version__}'" \
    && sh -c 'echo "=== setuptools metadata ==="; find / -xdev -iname "*setuptools*" 2>/dev/null | grep -E "dist-info|egg-info|\.whl" || true; echo "=== grep 70.3.0 ==="; grep -rn "70\.3\.0" /usr/local/lib/python3.11/ /opt/venv/ /usr/lib/python3/ 2>/dev/null | head -n 20 || true' \
    && (getent group 100 >/dev/null || groupadd -g 100 users) \
    && useradd -m -u 1000 -g 100 -s /bin/bash appuser \
    && mkdir -p /data /data/uploads /data/temp /app/logs /music \
    && chown -R 1000:100 /app /data /music

USER 1000:100

EXPOSE 9444

CMD ["python", "app.py"]
