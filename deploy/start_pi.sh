#!/bin/sh
set -eu
umask 077
root="${VOICEPI_ROOT:-$HOME/voicepi-me4}"
cd "$root"
set -a
. ./config/service.env
set +a
export HERMES_HOME="$root/hermes-profile"
export API_SERVER_KEY="$VOICEPI_HERMES_KEY"
export PYTHONPATH="$root/current"
if test -x "$root/runtime/ocr/bin/tesseract"; then
    export PATH="$root/runtime/ocr/bin:$PATH"
fi
case "${1:-}" in
    gateway) exec ./hermes/.venv/bin/hermes gateway run ;;
    voicepi) exec ./.venv/bin/python -B -m voicepi.app ;;
    *) printf 'Usage: %s gateway|voicepi\n' "$0" >&2; exit 2 ;;
esac
