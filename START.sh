#!/usr/bin/env bash
set -euo pipefail
exec bash "$(dirname -- "${BASH_SOURCE[0]}")/tools/python.sh" -m ashenmere_ascii "$@"
