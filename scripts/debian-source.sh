#!/bin/sh
# Run inside an expendable copy of the matching image, as root, with /out mounted.
set -eu
test "$(id -u)" = 0
test -d /out
cd /out
sed 's/^Types: deb$/Types: deb-src/' /etc/apt/sources.list.d/debian.sources >/etc/apt/sources.list.d/sunrain-src.sources
apt-get update
dpkg-query -W -f='${source:Package}=${source:Version}\n' | sort -u >source-versions.txt
: > unavailable.txt
while read -r spec; do
  apt-get source --download-only "$spec" || echo "$spec" >>unavailable.txt
done <source-versions.txt
if [ -s unavailable.txt ]; then
  echo 'See unavailable.txt for retired package versions. Use https://snapshot.debian.org/ to retrieve those versions.' >&2
  exit 1
fi
