#!/usr/bin/env bash
# Quick dev environment setup. Run from repo root.
set -euo pipefail

echo "→ Creating virtualenv"
python3 -m venv .venv
source .venv/bin/activate

echo "→ Installing dependencies"
pip install --upgrade pip -q
pip install -r requirements-dev.txt -q
pip install -e . -q

echo "→ Setting up pre-commit"
pre-commit install

if [[ ! -f .env ]]; then
    cp .env.example .env
    echo "→ Created .env from .env.example — add your ANTHROPIC_API_KEY"
else
    echo "→ .env already exists"
fi

echo ""
echo "Done. Activate with: source .venv/bin/activate"
echo "Then run: ops-agent --help"
