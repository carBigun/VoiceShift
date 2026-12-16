#!/bin/zsh
set -e
cd "${0:A:h}"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
if [[ ! -x .venv/bin/python ]]; then
    uv venv --python 3.11
    uv pip install -r requirements.txt
fi
.venv/bin/python fetch_models.py
exec .venv/bin/python app.py
