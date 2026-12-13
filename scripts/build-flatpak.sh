#!/usr/bin/env sh
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
BUILD_DIR="${BUILD_DIR:-$ROOT/.flatpak-build}"
REPO_DIR="${REPO_DIR:-$ROOT/.flatpak-repo}"
BUNDLE="${1:-$ROOT/Moodlanket.flatpak}"

flatpak-builder --force-clean --default-branch=stable --install-deps-from=flathub --repo="$REPO_DIR" \
  "$BUILD_DIR" "$ROOT/flatpak/com.zexyrus.Moodlanket.yml"
flatpak build-bundle "$REPO_DIR" "$BUNDLE" com.zexyrus.Moodlanket stable \
  --runtime-repo=https://flathub.org/repo/flathub.flatpakrepo
printf 'Built Flatpak bundle: %s\n' "$BUNDLE"
