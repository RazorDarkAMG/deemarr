FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip "setuptools>=84.1.0" wheel \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -c 'import pathlib, re; p = pathlib.Path("/opt/venv/lib/python3.11/site-packages/deezer/utils.py"); src = p.read_text(encoding="utf-8") if p.is_file() else ""; patched, n = re.subn(r"track\[([\x27\"])MEDIA\1\]\[0\]\[([\x27\"])HREF\2\]", "(track.get(\x27MEDIA\x27, [{}])[0].get(\x27HREF\x27, \x27\x27) if track.get(\x27MEDIA\x27) else \x27\x27)", src); (p.write_text(patched, encoding="utf-8"), print(f"[Dockerfile] Patched {n} empty-MEDIA guard(s) in {p}")) if n else None' \
    && python -c 'import pathlib; pathlib.Path("/opt/venv/lib/python3.11/site-packages/pkg_resources.py").write_text("import importlib.metadata as _md, importlib.resources as _res\nfrom pathlib import Path as _P\n\nclass DistributionNotFound(Exception): pass\n\nclass _Dist:\n    def __init__(self, n):\n        self.project_name = n\n        try:\n            self.version = _md.version(n)\n        except _md.PackageNotFoundError as e:\n            raise DistributionNotFound(n) from e\n\ndef get_distribution(n): return _Dist(n)\ndef resource_filename(p, r): return str(_P(_res.files(p)) / r)\ndef resource_string(p, r): return (_P(_res.files(p)) / r).read_bytes()\ndef resource_exists(p, r): return (_P(_res.files(p)) / r).exists()\n")' \
    && rm -rf /opt/venv/lib/python3.11/site-packages/pip* \
              /opt/venv/lib/python3.11/site-packages/wheel* \
              /opt/venv/bin/pip* \
              /opt/venv/bin/wheel*

FROM python:3.11-slim AS runtime

ARG APP_VERSION=dev

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_VERSION=${APP_VERSION} \
    HOME=/home/appuser \
    XDG_CONFIG_HOME=/app/.xdg \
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
    && XDG_CONFIG_HOME=/tmp/deemon-check deemon --version \
    && rm -rf /tmp/deemon-check \
    && sh -c 'if grep -rn "70\.3\.0" /usr/local/lib/python3.11/ /opt/venv/ /usr/lib/python3/ 2>/dev/null; then echo "Stale 70.3.0 reference found!"; exit 1; fi' \
    && (getent group 1000 >/dev/null || groupadd -g 1000 appuser) \
    && useradd -m -u 1000 -g 1000 -s /bin/bash appuser \
    && mkdir -p /data /data/uploads /data/temp /data/.xdg /logs /app/logs /music /app/.xdg /home/appuser/.config \
    && rm -rf /app/.xdg/deemon /home/appuser/.config/deemon /data/.xdg/deemon \
    && ln -sfn /data /app/.xdg/deemon \
    && ln -sfn /data /home/appuser/.config/deemon \
    && ln -sfn /data /data/.xdg/deemon \
    && chown -R 1000:1000 /app /data /logs /music /home/appuser

USER 1000:1000

EXPOSE 9444

CMD ["python", "app.py"]
