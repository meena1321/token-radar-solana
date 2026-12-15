#!/bin/sh
# Token Radar - Solana Edition dashboard launcher.
# Usage: ./start-dashboard.sh [port]   (default 8770, binds 127.0.0.1)
set -e
cd "$(dirname "$0")"
PORT="${1:-8770}"
exec python3 server.py --port "$PORT" --host 127.0.0.1
