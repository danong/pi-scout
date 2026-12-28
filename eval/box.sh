#!/bin/bash
# $1 is the only checkout visible. No host home, network, processes or inherited environment.
set -eu
here=$(dirname "$(realpath "$0")")
access=$1
tree=$2
shift 2
if [[ $1 == --pi ]]; then
  shift
  set -- --ro-bind "$here/../node_modules" /app/node_modules --ro-bind /usr/share/nodejs/semver /app/node_modules/semver --ro-bind "$here/tool.mjs" /app/tool.mjs node /app/tool.mjs "$@"
fi
exec bwrap --unshare-all --die-with-parent --new-session --clearenv \
  --ro-bind /usr/libexec /usr/libexec --ro-bind /usr/bin /usr/bin --ro-bind /usr/lib /usr/lib --ro-bind /usr/share /usr/share \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind /usr/lib64 /usr/lib64 --ro-bind /usr/include /usr/include \
  --proc /proc --dev /dev --tmpfs /tmp --dir /home --setenv HOME /tmp \
  --setenv PATH /tools:/usr/bin --setenv LANG C.UTF-8 --setenv PYTHONDONTWRITEBYTECODE 1 \
  --setenv PYTHONPATH /work/src:/deps --ro-bind "$here/cache/deps" /deps \
  --ro-bind "$here/cache/bin" /tools "$access" "$tree" /work --chdir /work "$@"
