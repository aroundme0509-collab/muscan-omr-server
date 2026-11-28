FROM python:3.12.14-slim-bookworm
ARG MODEL_BUNDLE=509
ENV MUSCAN_BUNDLE=${MODEL_BUNDLE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MUSCAN_ROOT=/srv MUSCAN_DATA=/var/lib/muscan MUSCAN_PUBLIC_KEY=/run/secrets/jwt-public.pem
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.lock ./requirements.lock
RUN pip install --no-cache-dir -r requirements.lock
COPY vendor/homr ./vendor/homr
COPY bundles ./bundles
COPY schemas ./schemas
COPY muscan_server ./muscan_server
COPY tools ./tools
COPY config/policies.json ./config/policies.json
COPY contracts ./contracts
COPY LICENSE README.md THIRD_PARTY.md Dockerfile compose.yaml Caddyfile Start-Local.ps1 .gitignore .gitattributes .dockerignore ./
RUN python tools/prepare_engine.py --aliases-only && python -c "from muscan_server.config import Settings; from muscan_server.engine import verify; verify(Settings.environment())" && python tools/build_source.py && groupadd -g 10001 muscan && useradd -u 10001 -g 10001 -M muscan && mkdir -p /var/lib/muscan && chown -R 10001:10001 /var/lib/muscan
ENV MUSCAN_DATA=/tmp/muscan MUSCAN_ROLE=api
USER 10001:10001
CMD ["python","-m","uvicorn","muscan_server.cloud_app:create_app","--factory","--host","0.0.0.0","--port","8000","--proxy-headers","--forwarded-allow-ips=*","--no-access-log"]
