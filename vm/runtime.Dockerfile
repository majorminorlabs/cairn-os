FROM ghcr.io/astral-sh/uv:0.13.7 AS uv
FROM debian:trixie-slim
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git && rm -rf /var/lib/apt/lists/*
ENV UV_PYTHON_INSTALL_DIR=/opt/hermes/python UV_PROJECT_ENVIRONMENT=/opt/hermes/env
WORKDIR /opt/hermes/source
ADD source.tar.gz ./
RUN uv sync --frozen --extra mcp --extra voice --extra piper --extra wake-openwakeword --no-dev --python 3.14 --managed-python && /opt/hermes/env/bin/hermes --version
# The speech files (faster-whisper base and the Piper en_US lessac medium voice) are not part of the
# image: desktop/get-voice.sh downloads them once, checked against pinned SHA-256 sums, the first time
# the microphone key is pressed. That keeps the installer under GitHub's 2 GB file limit.
