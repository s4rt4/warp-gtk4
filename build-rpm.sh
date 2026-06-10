#!/usr/bin/env bash
# Build the warp-gtk4 GUI RPM and the webkit2gtk3-compat shim RPM.
set -euo pipefail

NAME=warp-gtk4
VERSION=0.2.2
HERE="$(cd "$(dirname "$0")" && pwd)"

command -v rpmbuild >/dev/null || {
    echo "rpmbuild not found. Install with: sudo dnf install rpm-build rpmdevtools" >&2
    exit 1
}

rpmdev-setuptree

# Build the source tarball. Inside a git repo we use 'git archive' so that
# gitignored files (e.g. Cloudflare's artwork under assets/) are never shipped.
TARBALL="$HOME/rpmbuild/SOURCES/${NAME}-${VERSION}.tar.gz"
if git -C "$HERE" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "$HERE" archive --format=tar.gz \
        --prefix="${NAME}-${VERSION}/" -o "$TARBALL" HEAD
else
    tar czf "$TARBALL" --transform "s,^,${NAME}-${VERSION}/," \
        warp_gtk4.py README.md LICENSE data
fi

cp "$HERE/rpm/warp-gtk4.spec"          "$HOME/rpmbuild/SPECS/"
cp "$HERE/rpm/webkit2gtk3-compat.spec" "$HOME/rpmbuild/SPECS/"

rpmbuild -ba "$HOME/rpmbuild/SPECS/warp-gtk4.spec"
rpmbuild -ba "$HOME/rpmbuild/SPECS/webkit2gtk3-compat.spec"

echo
echo "Built RPMs:"
find "$HOME/rpmbuild/RPMS" -type f \
    \( -name "${NAME}-${VERSION}*.rpm" -o -name "webkit2gtk3-compat-*.rpm" \)
