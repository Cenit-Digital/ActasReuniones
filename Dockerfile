# Imagen del supervisor de las actas: ghcr.io/cenit-digital/actas-supervisor (workflow imagen.yml). La misma imagen sirve el
# panel de F2 con otro argumento (`args: ["actas.panel"]`, KubernetesInfrastructure#287).
# Solo Python, psycopg, websockets y lo del panel (Starlette, Jinja2, python-multipart y uvicorn): Chromium va en su propio
# contenedor (imagen oficial de Playwright por digest), sin ningún Secret. Raíz de solo lectura, sin capacidades y con usuario
# sin privilegios (lo fija también el pod).

# Python 3.12.16, manifiesto linux/amd64. La base aún no incorpora la corrección de zlib de Debian DSA-6613-1 ni la de libzstd1
# (CVE-2026-124851, HIGH, arreglada en -1+deb13u1; trivy de la CI lo marca desde el 2026-11-25), ni la de OpenSSL
# (CVE-2026-107494 y CVE-2026-124709, HIGH, DSA-6682-1, arregladas en 3.5.10-1~deb13u1; la base trae la 3.5.7-1~deb13u3 y la
# más nueva, sha256:4a68d316… del 2026-11-24, la 3.5.9). Tampoco glibc 2.41-12+deb13u6 (libc6 y libc-bin, CVE-2026-136270, HIGH;
# trae la +deb13u4) ni shadow 1:4.17.5-0+deb13u1 (login.defs y passwd, CVE-2026-150246, HIGH; trae la 1:4.17.4-2): trivy de la CI
# los marca desde el 2026-12-18. Las cuatro versiones son las vigentes en trixie-security ese día.
FROM docker.io/library/python:3.12-slim-trixie@sha256:05a994d2344eb364cc186910f4fc8786a38215f39f00d0acc25bff33a08f4177 AS base
RUN apt-get update && apt-get install -y --no-install-recommends zlib1g=1:1.3.dfsg+really1.3.1-1+deb13u1 \
    libzstd1=1.5.7+dfsg-1+deb13u1 \
    libssl3t64=3.5.10-1~deb13u1 openssl=3.5.10-1~deb13u1 openssl-provider-legacy=3.5.10-1~deb13u1 \
    libc6=2.41-12+deb13u6 libc-bin=2.41-12+deb13u6 login.defs=1:4.17.5-0+deb13u1 passwd=1:4.17.5-0+deb13u1 \
    && rm -rf /var/lib/apt/lists/*

FROM base AS construir
# uv 0.13.5 (índice multiplataforma, `crane digest ghcr.io/astral-sh/uv:0.13.5`, 2026-10-24).
COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/actas/venv
WORKDIR /src
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY migraciones ./migraciones
COPY textos ./textos
RUN uv sync --locked --no-dev --no-editable

# Etapa final aplanada (una sola capa con la base ya parcheada + el venv): con `FROM base`, los paquetes que el RUN de arriba
# sustituye quedaban dos veces (la capa de la imagen oficial y la nuestra) y glibc llevó la imagen de 195 a 214 MB (tope 200).
# FROM scratch no hereda la configuración: PATH, LANG y PYTHON_VERSION son los de `crane config` del mismo digest
# (2026-12-18), literales, y el PATH antepone el venv como antes. GPG_KEY y PYTHON_SHA256 de la base solo verifican la
# compilación de Python en su Dockerfile oficial y no se usan al ejecutar; CMD (python3) tampoco: se fija abajo.
FROM scratch
COPY --from=base / /
COPY --from=construir /opt/actas/venv /opt/actas/venv
ENV PATH=/opt/actas/venv/bin:/usr/local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LANG=C.UTF-8 PYTHON_VERSION=3.12.16 PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
# El commit de la imagen, para el latido del supervisor (V4 de KubernetesInfrastructure#298): lo pasa imagen.yml (build-args).
# Al final, para no invalidar la caché de las capas de arriba.
ARG REVISION=""
ENV ACTAS_REVISION=$REVISION
ENTRYPOINT ["/opt/actas/venv/bin/python", "-I", "-u", "-m"]
CMD ["actas"]
