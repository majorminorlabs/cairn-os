#!/bin/sh
# Fetch public build inputs and assemble offline media. Run before build-guest.sh.
set -eu
cd "$(dirname "$0")/.."
cache="$PWD/.local-build"
media="$cache/guest-media"
mkdir -p "$media" "$cache/vm" "$cache/payload"
release=20261130-2678
revision=0009d168594ffabd0f326f9d63ac70bc264260fa
base="$cache/vm/debian-13-genericcloud-amd64.qcow2"
expected=f5bb8e84eb2b99de53f38b2cfaad68364bdcebace3007235c367678f03b628d18b09fc20ee214c25c85a6f3e6eb4cdb68fce9978337e8939ca1f35d76ecf8407
if ! test -f "$base"; then
    curl --retry 3 -fLSs "https://cloud.debian.org/images/cloud/trixie/$release/debian-13-genericcloud-amd64-$release.qcow2" -o "$base.partial"
    printf '%s  %s\n' "$expected" "$base.partial" | shasum -a 512 -c -
    mv "$base.partial" "$base"
fi
printf '%s  %s\n' "$expected" "$base" | shasum -a 512 -c -
src="$cache/hermes-upstream"
if ! test -d "$src/.git"; then git init -q "$src"; fi
if ! git -C "$src" cat-file -e "$revision^{commit}" 2>/dev/null; then
    git -C "$src" fetch --depth=1 https://github.com/NousResearch/hermes-agent.git "$revision"
fi
git -C "$src" archive --format=tar.gz "$revision" > "$cache/payload/source.partial"
mv "$cache/payload/source.partial" "$cache/payload/source.tar.gz"
docker build -t hermes-os/vm-tools:local vm
docker build --platform linux/amd64 -t hermes-os/chat-runtime:local -f vm/runtime.Dockerfile "$cache/payload"
docker run --rm --platform linux/amd64 --network none hermes-os/chat-runtime:local \
    tar -cf - -C / opt/hermes > "$media/runtime.partial"
mv "$media/runtime.partial" "$media/runtime.tar"
mkdir -p "$media/debs"
docker run --rm --platform linux/amd64 -v "$media/debs:/debs" \
    debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 \
    sh -ec 'apt-get update -qq; touch /tmp/empty-status
            apt-get -y --download-only --no-install-recommends -o Dir::State::status=/tmp/empty-status \
                -o Dir::Cache::archives=/debs install git gcc libc6-dev bubblewrap ca-certificates'
(cd "$media" && shasum -a 256 runtime.tar debs/*.deb > payload.sha256)
