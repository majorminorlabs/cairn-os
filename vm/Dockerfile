FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    qemu-system-x86 qemu-utils seabios genisoimage ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /vm
