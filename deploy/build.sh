#!/bin/sh
# Builds the Blood programs. Fetches the pinned compiler on first use, unless BLOOD names one.
#   deploy/build.sh web      web/packfit.wasm, the program that runs in the browser
#   deploy/build.sh test     every Blood test                                  (needs clang 16+ and lld)
#   deploy/build.sh site     blood/target/site, the web server                 (needs clang 16+ and lld)
#   deploy/build.sh odoo     blood/target/odoo, the exchange with Odoo         (needs clang 16+ and lld)
#   deploy/build.sh study    blood/target/study, table 13 of the submission    (needs clang 16+ and lld)
#   deploy/build.sh bridge   blood/target/bridge.wasm, the program as the Node tests call it
set -eu
VERSION=0.0.30
cd "$(dirname "$0")/.."

if [ -z "${BLOOD:-}" ]; then
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) ARCH=linux-x86_64 SHA=634709a5df3dcea0b6922ad6d48c426cfe92987f1457c4a13e678ab4915cf1ab ;;
    Linux-aarch64) ARCH=linux-arm64 SHA=db755c912a1de54152ba1cb7bebcc0cf7266356416df4f29e650df3bae96a387 ;;
    *) echo "No pinned compiler for this machine. Install Blood $VERSION and set BLOOD to its path." >&2; exit 1 ;;
  esac
  HOME_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/packfit/blood-$VERSION"
  BLOOD="$HOME_DIR/blood"
  if [ ! -x "$BLOOD" ]; then
    TMP=$(mktemp -d)
    trap 'rm -rf "$TMP"' EXIT
    curl -fsSL --retry 3 -o "$TMP/blood.tar.gz" "https://github.com/anomalyco/blood/releases/download/v$VERSION/blood-$VERSION-$ARCH.tar.gz"
    echo "$SHA  $TMP/blood.tar.gz" | sha256sum -c - >&2
    mkdir "$TMP/new" && tar -xzf "$TMP/blood.tar.gz" -C "$TMP/new"
    mkdir -p "$(dirname "$HOME_DIR")" && rm -rf "$HOME_DIR" && mv "$TMP/new" "$HOME_DIR"
  fi
fi

# Hosts such as Render's static sites have no clang. The one inside the Zig package is enough for WebAssembly.
zig_clang() {
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) URL=9d/ef/494f128ea7ec3345850bbd75d2cb7b987006fb5601c37543e8fa83e5e3d4/ziglang-0.14.1-py3-none-manylinux_2_12_x86_64.manylinux2010_x86_64.musllinux_1_1_x86_64.whl
      SHA=6eb9d4d759b292c83810dbee2e9e8e3fbfbf01d864e6e9811bae711fd74e1c2f ;;
    *) echo "Install clang 16 or newer and lld." >&2; exit 1 ;;
  esac
  DIR="${XDG_CACHE_HOME:-$HOME/.cache}/packfit/zig-0.14.1"
  if [ ! -x "$DIR/clang" ]; then
    NEW=$(mktemp -d)
    curl -fsSL --retry 3 -o "$NEW/zig.whl" "https://files.pythonhosted.org/packages/$URL"
    echo "$SHA  $NEW/zig.whl" | sha256sum -c - >&2
    python3 -I -m zipfile -e "$NEW/zig.whl" "$NEW"
    rm "$NEW/zig.whl"
    chmod +x "$NEW/ziglang/zig"
    for tool in clang wasm-ld; do
      printf '#!/bin/sh\nexec "%s/ziglang/zig" %s "$@"\n' "$DIR" "$tool" > "$NEW/$tool"
      chmod +x "$NEW/$tool"
    done
    mkdir -p "$(dirname "$DIR")" && rm -rf "$DIR" && mv "$NEW" "$DIR"
  fi
  export BLOOD_CC="$DIR/clang" BLOOD_WASM_LD="$DIR/wasm-ld"
}
if [ -z "${BLOOD_CC:-}" ]; then
  MAJOR=$(clang --version 2>/dev/null | sed -n 's/.*clang version \([0-9]*\).*/\1/p')
  if [ "${MAJOR:-0}" -lt 16 ] || ! command -v wasm-ld >/dev/null; then zig_clang; fi
fi

cd blood
mkdir -p target
# The binaries have to run on other machines than the one that builds them.
export BLOOD_CPU=generic
for part in "$@"; do
  case "$part" in
    web) "$BLOOD" build web.noop --release --opt s --target wasm32-unknown-unknown --emit cdylib -o ../web/packfit.wasm ;;
    bridge) "$BLOOD" build bridge.noop --target wasm32-unknown-unknown --emit cdylib -o target/bridge.wasm ;;
    test) "$BLOOD" test ;;
    test-site) "$BLOOD" test packfit site ;;                              # without the exchange, whose TLS library is C
    site|odoo|study) "$BLOOD" build "$part.main" --release -o "target/$part" ;;
    *) echo "unknown part: $part" >&2; exit 1 ;;
  esac
done
