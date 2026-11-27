#!/usr/bin/env bash
# Builds the pinned proof tools into $CERTIFY_TOOLS (default ~/.cache/certify-tools):
#   bin/roundingsat   RoundingSat (proof logging, VeriPB proof format 2.0)
#   bin/veripb        VeriPB 3.0.2, the checker certify.py trusts
#   venv2/bin/veripb  VeriPB 2.1 (optional second checker, CERTIFY_VERIPB2=1)
# Needs: git, cmake, a C++20 compiler, boost (headers), cargo; gmp + uv for VeriPB 2.
set -euo pipefail
DIR="${CERTIFY_TOOLS:-$HOME/.cache/certify-tools}"
ROUNDINGSAT_COMMIT=d4edbf7908a9bb951fd181940919e0f3ac7ab1ee   # master, 2026-03-03
VERIPB_COMMIT=f50be28430c8d141cbdbaa7f6dfae316d150f8e4        # main, 3.0.2, 2026-11-18
VERIPB2_COMMIT=b0d55dc87b5aaf55b14747be564a8e9060c081f3       # version2, 2.1.0.post134, 2025-06-05

mkdir -p "$DIR/src" "$DIR/bin"
fetch() {  # url dir commit
  [ -d "$DIR/src/$2/.git" ] || git clone -q "$1" "$DIR/src/$2"
  git -C "$DIR/src/$2" fetch -q origin
  git -C "$DIR/src/$2" checkout -q "$3"
}

fetch https://gitlab.com/MIAOresearch/software/roundingsat.git roundingsat $ROUNDINGSAT_COMMIT
cmake -S "$DIR/src/roundingsat" -B "$DIR/src/roundingsat/b" -DCMAKE_BUILD_TYPE=Release -Dsoplex=OFF >/dev/null
cmake --build "$DIR/src/roundingsat/b" -j 8 >/dev/null
cp "$DIR/src/roundingsat/b/roundingsat" "$DIR/bin/"

fetch https://gitlab.com/MIAOresearch/software/VeriPB.git VeriPB $VERIPB_COMMIT
(cd "$DIR/src/VeriPB" && cargo build --release -q)
cp "$DIR/src/VeriPB/target/release/veripb" "$DIR/bin/"

if [ "${CERTIFY_VERIPB2:-0}" = 1 ]; then
  fetch https://gitlab.com/MIAOresearch/software/VeriPB.git VeriPB2 $VERIPB2_COMMIT
  uv venv -q -p 3.12 "$DIR/venv2"
  inc="$(brew --prefix 2>/dev/null || echo /usr/local)"
  (cd "$DIR/src" && CPPFLAGS="-I$inc/include" LDFLAGS="-L$inc/lib" \
     uv pip install -q --python "$DIR/venv2/bin/python" ./VeriPB2)
fi

"$DIR/bin/veripb" --version
echo "tools in $DIR"
