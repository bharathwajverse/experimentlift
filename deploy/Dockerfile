# Official multi-arch manifest digests resolved from Docker Hub on 2026-12-08.
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS api
ARG BUILD_SHA=unknown
ARG VERSION=0.2.0
LABEL org.opencontainers.image.title="ExperimentLift API" \
      org.opencontainers.image.revision=$BUILD_SHA org.opencontainers.image.version=$VERSION
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY dist/runtime-wheelhouse/ /wheelhouse/
RUN python -c "import hashlib,json,pathlib; p=pathlib.Path('/wheelhouse'); d=json.loads((p/'runtime-dependencies.json').read_text()); assert all(hashlib.sha256((p/r['file']).read_bytes()).hexdigest()==r['sha256'] for r in d['wheels'])" \
    && python -m pip install --no-cache-dir --no-index --find-links /wheelhouse --upgrade pip==26.3 setuptools==84.2.1 /wheelhouse/experimentlift-*.whl \
    && python -m pip check \
    && python -c "import importlib.metadata as m,os,re; assert re.fullmatch('[0-9a-f]{40}',os.environ['BUILD_SHA']); assert m.version('experimentlift')==os.environ['VERSION']; assert os.environ['VERSION']=='0.1.0' or __import__('experimentlift.deployment',fromlist=['build_sha']).build_sha()==os.environ['BUILD_SHA']" \
    && python -c "import importlib.metadata as m,json; d=json.load(open('/wheelhouse/runtime-dependencies.json')); assert all(m.version(r['name'])==r['version'] for r in d['wheels'])" \
    && cp /wheelhouse/runtime-dependencies.json /app/runtime-dependencies.json \
    && rm -rf /wheelhouse \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "experimentlift.api.app:create_app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]

FROM api AS migrate
COPY migrations/ /app/migrations/
COPY alembic.ini /app/alembic.ini
COPY deploy/migrate.py /app/migrate.py
CMD ["python", "/app/migrate.py"]

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS web-unpack
COPY dist/experimentlift-web-*.zip /artifacts/
RUN python -c "import glob,zipfile; zipfile.ZipFile(glob.glob('/artifacts/*.zip')[0]).extractall('/web')"

FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS web
ARG BUILD_SHA=unknown
ARG VERSION=0.2.0
LABEL org.opencontainers.image.title="ExperimentLift web" \
      org.opencontainers.image.revision=$BUILD_SHA org.opencontainers.image.version=$VERSION
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /app
COPY --from=web-unpack /web/ /app/
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && node -e "const m=require('./build-metadata.json'); if(m.sha!==process.env.BUILD_SHA || m.version!==process.env.VERSION || !/^[0-9a-f]{40}$/.test(m.sha)) process.exit(1)" \
    && rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx
USER 10001:10001
EXPOSE 3000
CMD ["node", "start-web.mjs"]
