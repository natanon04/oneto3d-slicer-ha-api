# Production slicer-worker: Linux amd64 + pinned OrcaSlicer v2.4.2 AppImage.
# Ubuntu 24.04 base matches OrcaSlicer_Linux_AppImage_Ubuntu2404 (glibc >= 2.38).
# Build: docker build --platform linux/amd64 -f docker/Dockerfile.worker .
FROM --platform=linux/amd64 ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        python3-pip \
        python3-venv \
        ca-certificates \
        curl \
        libgl1 \
        libopengl0 \
        libglu1-mesa \
        libglib2.0-0 \
        libgomp1 \
        libwebkit2gtk-4.1-0 \
        libgtk-3-0 \
        libnss3 \
        libx11-6 \
        libsm6 \
        libice6 \
        libxrender1 \
        libfontconfig1 \
        libxcb1 \
        xvfb \
        xauth \
        libxkbcommon0 \
        libdbus-1-3 \
        libegl1 \
        libgstreamer1.0-0 \
        libgstreamer-plugins-base1.0-0 \
        squashfs-tools \
        p7zip-full \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/bin/python3 /usr/local/bin/python3

COPY docker/orca-headless.sh /usr/local/bin/orca-headless
COPY docker/install_orcaslicer.sh /tmp/install_orcaslicer.sh
RUN chmod +x /usr/local/bin/orca-headless /tmp/install_orcaslicer.sh \
    && /tmp/install_orcaslicer.sh \
    && rm -f /tmp/install_orcaslicer.sh
COPY docker/write_preset_manifest.sh /tmp/write_preset_manifest.sh
COPY docker/flatten_presets_cli.py /tmp/flatten_presets_cli.py
COPY slicer_service/orca/flatten_presets.py /tmp/flatten_presets.py
COPY profiles/quote /opt/orcaslicer/quote-src
RUN chmod +x /tmp/write_preset_manifest.sh /tmp/flatten_presets_cli.py \
    && ORCA_INSTALL_ROOT=/opt/orcaslicer/current /tmp/write_preset_manifest.sh \
    && rm -f /tmp/write_preset_manifest.sh /tmp/flatten_presets_cli.py /tmp/flatten_presets.py

WORKDIR /app
COPY pyproject.toml /app/pyproject.toml
COPY slicer_service /app/slicer_service
COPY workers /app/workers
COPY migrations /app/migrations
COPY alembic.ini /app/alembic.ini
COPY profiles /app/profiles
COPY docker/docker-entrypoint-worker.sh /app/docker-entrypoint-worker.sh
RUN python3 -m pip install --no-cache-dir --break-system-packages . \
    && chmod +x /app/docker-entrypoint-worker.sh

ENV PYTHONPATH=/app
ENV ORCASLICER_BIN=/usr/local/bin/orca-slicer
ENV JOB_TEMP_ROOT=/tmp/slicer/jobs

CMD ["/app/docker-entrypoint-worker.sh"]

# --- Home Assistant add-on: everything the Ubuntu stack runs, in one container. ---
# scripts/build_haos_addon.sh appends this to slicer-service/docker/Dockerfile.worker,
# so both machines get the same OrcaSlicer and presets.
RUN apt-get update \
    && apt-get install -y --no-install-recommends redis-server supervisor \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m pip install --no-cache-dir --break-system-packages ".[convert]" \
    && python3 -c "from OCP.STEPControl import STEPControl_Reader; from OCP.StlAPI import StlAPI_Writer"

# cloudflared 2026.12.2
COPY --from=cloudflare/cloudflared@sha256:dc11db6ef602e6817b15649c3273ed7f468119fbe90d2879bcac2d2b5b52cf8a /usr/local/bin/cloudflared /usr/local/bin/cloudflared

COPY addon/start.py addon/supervisord.conf /addon/
CMD ["python3", "/addon/start.py"]
