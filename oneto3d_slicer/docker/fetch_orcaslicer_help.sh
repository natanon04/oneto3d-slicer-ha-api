#!/bin/bash
# Legacy all-in-one probe — run inside native Linux x86_64 (not Docker-on-ARM Mac).
# Prefer: docker/ubuntu/01_verify_checksum.sh … 04_find_profiles.sh on Ubuntu HomeLab.
set -euo pipefail
VER=v2.4.2
FILE=OrcaSlicer_Linux_AppImage_Ubuntu2404_V2.4.2.AppImage
URL="https://github.com/OrcaSlicer/OrcaSlicer/releases/download/${VER}/${FILE}"
SHA=d12fb8c8eac1aecd2dfb6377acd48f994f8fa439ed5292fa532dd82880f029fd
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends curl ca-certificates
curl -L --fail -o /tmp/orca.AppImage "$URL"
echo "${SHA}  /tmp/orca.AppImage" | sha256sum -c
chmod +x /tmp/orca.AppImage
cd /tmp
./orca.AppImage --appimage-extract
echo "===== TREE (binaries) ====="
find /tmp/squashfs-root -type f -perm -111 \( -iname '*orca*' -o -iname 'AppRun' \) | head -50
echo "===== HELP ====="
if [ -x /tmp/squashfs-root/AppRun ]; then
  /tmp/squashfs-root/AppRun -h > /tmp/orca-help.txt 2>&1 || true
elif [ -x /tmp/squashfs-root/usr/bin/orca-slicer ]; then
  /tmp/squashfs-root/usr/bin/orca-slicer -h > /tmp/orca-help.txt 2>&1 || true
fi
wc -l /tmp/orca-help.txt || true
head -c 8000 /tmp/orca-help.txt || true
echo
echo "===== PROFILES ====="
find /tmp/squashfs-root -type d \( -iname '*profile*' -o -iname '*preset*' \) | head -40
find /tmp/squashfs-root -iname '*bambu*' -o -iname '*A1*' | head -40
find /tmp/squashfs-root -iname '*PETG*' -o -iname '*petg*' | head -40
