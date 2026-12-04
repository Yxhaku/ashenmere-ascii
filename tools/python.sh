#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
root=$PWD
runtime=$root/.runtime
venv=$runtime/app-linux
python=$venv/bin/python
export PYTHONPATH="$root/src"
export PYTHONPYCACHEPREFIX="$runtime/pycache-linux"
export PIP_CACHE_DIR="$runtime/pip-cache"
export PIP_DISABLE_PIP_VERSION_CHECK=1
export TMPDIR="$runtime/tmp"
mkdir -p -- "$TMPDIR"

if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
    echo 'This launcher needs Linux x86_64. On Windows, use START.bat.' >&2
    exit 1
fi

if [[ ! -x $python ]]; then
    # setup-python and version managers can expose only the unversioned command.
    for candidate in python3.15 python3.14 python3.13 python3.12 python3; do
        if "$candidate" -c 'import ensurepip, platform, sys, sysconfig; sys.exit(not (platform.python_implementation() == "CPython" and (3, 12) <= sys.version_info[:2] <= (3, 15) and not sysconfig.get_config_var("Py_GIL_DISABLED")))' 2>/dev/null; then
            "$candidate" -m venv "$venv"
            break
        fi
    done
fi
if [[ ! -x $python ]] || ! "$python" -m pip --version >/dev/null; then
    echo 'Install standard x86_64 CPython 3.12–3.15 with venv and pip. If necessary, rename .runtime/app-linux and retry.' >&2
    exit 1
fi

if ! "$python" -m pip install --dry-run --no-index --only-binary=:all: -r requirements.txt >/dev/null 2>&1 ||
   ! "$python" -m pip check >/dev/null; then
    "$python" -m pip install --only-binary=:all: -r requirements.txt
    "$python" -m pip check
fi
exec "$python" "$@"
