#!/bin/sh
# Download the speech files once: the speech-recognition model (faster-whisper base) and the voice
# Hermes answers with (Piper en_US lessac medium). They are not in the installer, which keeps it
# under GitHub's 2 GB file limit; the seat runs this the first time the microphone key is pressed.
# Every file is checked against a pinned SHA-256 before anything is put in place. After this, speech
# works offline.
set -eu
whisper=/opt/hermes/models/faster-whisper-base
voices=/opt/hermes/voices
model=https://huggingface.co/Systran/faster-whisper-base/resolve/main
voice=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium
state=${XDG_STATE_HOME:-$HOME/.local/state}
mkdir -p "$state"

# Only one download at a time.
exec 9>"$state/cairn-get-voice.lock"
flock -n 9 || { echo "already downloading"; exit 3; }

if test -s "$whisper/model.bin" && test -s "$voices/en_US-lessac-medium.onnx"; then
    exit 0
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# directory  name  url  sha256
while read -r dir name url sum; do
    test -n "$dir" || continue
    wget -q --tries=3 --timeout=30 -O "$tmp/$name" "$url?download=true"
    echo "$sum  $tmp/$name" | sha256sum -c --quiet -
done <<EOF
$whisper config.json $model/config.json 56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a
$whisper tokenizer.json $model/tokenizer.json fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab
$whisper vocabulary.txt $model/vocabulary.txt 34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913
$whisper model.bin $model/model.bin d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9
$voices en_US-lessac-medium.onnx.json $voice/en_US-lessac-medium.onnx.json efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0
$voices en_US-lessac-medium.onnx $voice/en_US-lessac-medium.onnx 5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f
EOF

sudo -n install -d -m 0755 "$whisper" "$voices"
sudo -n install -m 0644 "$tmp/config.json" "$tmp/tokenizer.json" "$tmp/vocabulary.txt" "$whisper/"
sudo -n install -m 0644 "$tmp/en_US-lessac-medium.onnx.json" "$voices/"
# The two large files last, so "ready" (both present) means everything arrived.
sudo -n install -m 0644 "$tmp/model.bin" "$whisper/"
sudo -n install -m 0644 "$tmp/en_US-lessac-medium.onnx" "$voices/"
echo "voice ready"
