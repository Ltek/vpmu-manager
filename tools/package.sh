#!/usr/bin/env bash
# Build into release/ (git-ignored): vpmu-manager-v<version>-win64-portable.zip (the one the update check looks for)
# and vpmu-manager-latest.zip (the same file, for the README's link). Carries the Python.org embeddable runtime.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_EMBED_URL="https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
VERSION="$(python3 -c "from vm_version import VERSION; print(VERSION)")"
grep -q "^## v$VERSION\$" CHANGELOG.md || { echo "CHANGELOG.md has no '## v$VERSION' entry" >&2; exit 1; }
python3 -m unittest discover -s tests

rm -rf build release
mkdir -p build/vpmumanager/python build/vpmumanager/snapshot release
cp ./*.py page.html run_manager.bat run_manager_console.bat README.md CHANGELOG.md LICENSE build/vpmumanager/
cp snapshot/supported.md snapshot/vpuniverse.json build/vpmumanager/snapshot/
curl -fsSL -o build/python-embed.zip "$PYTHON_EMBED_URL"
unzip -q build/python-embed.zip -d build/vpmumanager/python
# let the embedded Python import the app's modules in the parent folder
for pth in build/vpmumanager/python/python*._pth; do printf '..\r\n' >> "$pth"; done
name="vpmu-manager-v$VERSION-win64-portable"
(cd build && python3 -c "import shutil; shutil.make_archive('../release/$name', 'zip', '.', 'vpmumanager')")
cp "release/$name.zip" release/vpmu-manager-latest.zip
rm -rf build
echo "built release/$name.zip and release/vpmu-manager-latest.zip"
