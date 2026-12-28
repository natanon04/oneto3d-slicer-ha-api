#!/bin/bash
# Install pinned OrcaSlicer AppImage into /opt/orcaslicer (linux/amd64 worker image).
set -euo pipefail

ARCH="$(uname -m)"
echo "install_orcaslicer.sh: container uname -m=$ARCH"
if [ "$ARCH" != "x86_64" ]; then
  echo "install_orcaslicer.sh: expected x86_64 container (use docker build --platform linux/amd64)" >&2
  exit 1
fi

extract_appimage() {
  local appimage="$1"
  local dir
  dir="$(dirname "$appimage")"
  local base
  base="$(basename "$appimage")"
  cd "$dir"
  if ./"$base" --appimage-extract 2>/dev/null; then
    echo "install_orcaslicer.sh: extracted via --appimage-extract"
    return 0
  fi
  echo "install_orcaslicer.sh: --appimage-extract failed (common under QEMU); trying SquashFS extract" >&2
  rm -rf squashfs-root orca-rootfs.squashfs squashfs-root-extract orca-7z-stage

  local offset
  offset="$(python3 - "$appimage" <<'PY'
import sys
path = sys.argv[1]
with open(path, "rb") as f:
    data = f.read()
for magic in (b"hsqs", b"sqsh"):
    off = data.rfind(magic)
    if off > 0:
        print(off)
        break
else:
    sys.exit(1)
PY
  )" || true
  if [ -n "$offset" ]; then
    dd if="$appimage" bs=1 skip="$offset" of=orca-rootfs.squashfs status=none
    if unsquashfs -force -d squashfs-root orca-rootfs.squashfs >/dev/null 2>&1; then
      echo "install_orcaslicer.sh: extracted via unsquashfs at offset $offset"
      return 0
    fi
    rm -rf squashfs-root orca-rootfs.squashfs
  fi

  mkdir -p orca-7z-stage
  if 7z x -y "$base" "-oorca-7z-stage" >/dev/null 2>&1; then
    if [ -f orca-7z-stage/AppRun ] && [ -d orca-7z-stage/usr ]; then
      mv orca-7z-stage squashfs-root
      echo "install_orcaslicer.sh: extracted via 7z (embedded SquashFS)"
      return 0
    fi
  fi
  rm -rf orca-7z-stage
  if 7z x -y "$base" >/dev/null 2>&1; then
    :
  fi
  if [ -f AppRun ] && [ -d usr ]; then
    mkdir -p squashfs-root
    for item in *; do
      if [ "$item" = "$base" ] || [ "$item" = "squashfs-root" ]; then
        continue
      fi
      mv "$item" squashfs-root/
    done
    echo "install_orcaslicer.sh: extracted via 7z (embedded SquashFS, cwd)"
    return 0
  fi
  if [ -f squashfs-root ] && [ ! -d squashfs-root ]; then
    unsquashfs -force -d squashfs-root-extract squashfs-root >/dev/null
    rm -f squashfs-root
    mv squashfs-root-extract squashfs-root
    echo "install_orcaslicer.sh: extracted via 7z + unsquashfs file"
    return 0
  fi
  if [ -d squashfs-root ]; then
    echo "install_orcaslicer.sh: extracted via 7z (squashfs-root dir)"
    return 0
  fi
  echo "install_orcaslicer.sh: all AppImage extract methods failed" >&2
  return 1
}

VERSION_TAG="${ORCASLICER_RELEASE_TAG:-v2.4.2}"
FILENAME="${ORCASLICER_APPIMAGE_FILENAME:-OrcaSlicer_Linux_AppImage_Ubuntu2404_V2.4.2.AppImage}"
EXPECTED_SHA="${ORCASLICER_APPIMAGE_SHA256:-d12fb8c8eac1aecd2dfb6377acd48f994f8fa439ed5292fa532dd82880f029fd}"
URL="https://github.com/OrcaSlicer/OrcaSlicer/releases/download/${VERSION_TAG}/${FILENAME}"

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

curl -fsSL -o "${WORKDIR}/${FILENAME}" "$URL"
echo "${EXPECTED_SHA}  ${WORKDIR}/${FILENAME}" | sha256sum -c
chmod +x "${WORKDIR}/${FILENAME}"

extract_appimage "${WORKDIR}/${FILENAME}"
cd "${WORKDIR}"

INSTALL_ROOT="/opt/orcaslicer"
rm -rf "${INSTALL_ROOT}/current"
mkdir -p "${INSTALL_ROOT}"
mv squashfs-root "${INSTALL_ROOT}/current"

resolve_binary() {
  # AppRun sets LD_LIBRARY_PATH via libexec/orca-slicer-env (required for Ubuntu 24.04 build).
  if [ -x "${INSTALL_ROOT}/current/AppRun" ]; then
    echo "${INSTALL_ROOT}/current/AppRun"
    return
  fi
  if [ -x "${INSTALL_ROOT}/current/usr/bin/orca-slicer" ]; then
    echo "${INSTALL_ROOT}/current/usr/bin/orca-slicer"
    return
  fi
  local found
  found="$(find "${INSTALL_ROOT}/current" -type f -name 'orca-slicer' 2>/dev/null | head -1)"
  if [ -n "$found" ] && [ -x "$found" ]; then
    echo "$found"
    return
  fi
  return 1
}

BIN="$(resolve_binary)" || {
  echo "install_orcaslicer.sh: could not locate orca-slicer inside AppImage extract" >&2
  exit 1
}

ln -sf "$BIN" /usr/local/bin/orca-slicer
echo "Installed orca-slicer -> $BIN"

# Manifest/flatten runs in a later Docker layer so preset changes do not re-download Orca.
