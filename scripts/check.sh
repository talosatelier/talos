#!/usr/bin/env bash
# Lo mismo que correrá el CI: formato, lint y pruebas del núcleo (nucleo/).
# Sale con el código real del primer paso que falle (set -e).
set -euo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$HOME/.cargo/bin:$PATH"
cd "$raiz/nucleo"

echo "== cargo fmt --check"
cargo fmt --check
echo "== cargo clippy --all-targets -- -D warnings"
cargo clippy --all-targets -- -D warnings
echo "== cargo test"
cargo test
