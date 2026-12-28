FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip "setuptools>=84.1.0" wheel \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && rm -rf /opt/venv/lib/python3.11/site-packages/pip* \
              /opt/venv/lib/python3.11/site-packages/wheel* \
              /opt/venv/bin/pip* \
              /opt/venv/bin/wheel*

FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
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
    && which deemon \
    && deemon --version \
    && sh -c 'if grep -rn "70\.3\.0" /usr/local/lib/python3.11/ /opt/venv/ /usr/lib/python3/ 2>/dev/null; then echo "Stale 70.3.0 reference found!"; exit 1; fi' \
    && (getent group 100 >/dev/null || groupadd -g 100 users) \
    && useradd -m -u 1000 -g 100 -s /bin/bash appuser \
    && mkdir -p /data /data/uploads /data/temp /logs /app/logs /music \
    && chown -R 1000:100 /app /data /logs /music

USER 1000:100

EXPOSE 9444

CMD ["python", "app.py"]
