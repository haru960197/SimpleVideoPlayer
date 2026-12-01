#!/usr/bin/env bash
cd "$(dirname "$0")"

if [ ! -d ".venv" ] || [ ! -x ".venv/bin/python" ]; then
    echo "仮想環境が見つかりません。先に ./setup.sh を実行してください。" >&2
    exit 1
fi

exec ".venv/bin/python" player.py "$@"
