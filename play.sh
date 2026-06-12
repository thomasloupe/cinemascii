#!/usr/bin/env bash
# Convenience launcher (Linux/macOS): run cinemascii using the project venv.
# Usage: ./play.sh MOVIE.mp4 [options]   or   ./play.sh https://youtu.be/... [options]
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$DIR/.venv/bin/python" "$DIR/asciimovie.py" "$@"
