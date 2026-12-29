#!/bin/sh
# Builds dist/wrfic_<version>_all.deb from this repository.
# Run from the repository root:   sh packaging/build_deb.sh
# Needs only dpkg-deb and python3 (both are on every Ubuntu).
set -eu

VERSION=$(python3 -c "import re; print(re.search(r'__version__ = \"(.+?)\"', open('src/wrfic/__init__.py').read()).group(1))")
DEB_VERSION=$(echo "$VERSION" | sed 's/rc/~rc/')   # so 1.1.0~rc1 sorts before 1.1.0 in apt
ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT

# the Python package, shared by every Python 3 on the system
mkdir -p "$ROOT/usr/lib/python3/dist-packages"
cp -r src/wrfic "$ROOT/usr/lib/python3/dist-packages/"
find "$ROOT" -name __pycache__ -prune -exec rm -rf {} +

# the `wrfic` command
mkdir -p "$ROOT/usr/bin"
cat > "$ROOT/usr/bin/wrfic" <<'EOF'
#!/usr/bin/python3
import sys
from wrfic.cli import main
sys.exit(main())
EOF

# Tab completion, loaded automatically by Ubuntu's bash
mkdir -p "$ROOT/usr/share/bash-completion/completions"
PYTHONPATH=src python3 -m wrfic completion bash > "$ROOT/usr/share/bash-completion/completions/wrfic"

# license and changelog
mkdir -p "$ROOT/usr/share/doc/wrfic"
cp LICENSE "$ROOT/usr/share/doc/wrfic/copyright"
cp CHANGELOG.md "$ROOT/usr/share/doc/wrfic/"

# package information
mkdir -p "$ROOT/DEBIAN"
SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<EOF
Package: wrfic
Version: $DEB_VERSION
Section: science
Priority: optional
Architecture: all
Depends: python3 (>= 3.10)
Installed-Size: $SIZE
Maintainer: Arnob Kumar Sen <ArnobSen85@users.noreply.github.com>
Homepage: https://github.com/ArnobSen85/wrfic
Description: download GFS and FNL data for WRF initial and boundary conditions
 wrfic downloads GFS 0.25 degree forecast files for one run, or FNL 0.25 and
 1 degree analyses, with a single command, picking the archive by date
 (NOAA on AWS, NCAR GDEX, NOAA NOMADS).
 It continues interrupted downloads, checks that every file is complete, and
 prints the WPS commands and namelist.wps lines to use next.
EOF

# after install: precompile the Python files; before removal: delete what Python compiled
cat > "$ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
python3 -m compileall -q /usr/lib/python3/dist-packages/wrfic >/dev/null 2>&1 || true
EOF
cat > "$ROOT/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
rm -rf /usr/lib/python3/dist-packages/wrfic/__pycache__
EOF

# owner root, files readable by everyone, the command and scripts executable
find "$ROOT" -type d -exec chmod 755 {} +
find "$ROOT" -type f -exec chmod 644 {} +
chmod 755 "$ROOT/usr/bin/wrfic" "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm"

mkdir -p dist
dpkg-deb --root-owner-group --build "$ROOT" "dist/wrfic_${DEB_VERSION}_all.deb"
echo "Built dist/wrfic_${DEB_VERSION}_all.deb"
