#!/bin/sh
# Build the ru-linux Live rootfs; optional zstd tar archive. BSD-2-Clause.
set -eu
SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
# shellcheck source=lib/rootfs.sh
. "$SCRIPT_DIR/lib/rootfs.sh"
usage() {
    cat <<EOF
Usage: $0 [-P minimal|installer] [-A apk] [-a x86_64] [-r REPO ...]
          [-k KEYDIR] [-U] [-p 'EXTRA PACKAGES'] [-o rootfs.tar.zst] [-n] [BUILD_DIR]
The new BUILD_DIR contains rootfs/, repositories and packages.plan.
-r accepts a flat builder repository, an x86_64 repository or Packages.adb.
With no -r, use the ru-linux/settings APKv3 mirror contract.
-n writes only the repository/package plan and needs no root privileges.
-U explicitly permits unsigned packages for development only.
EOF
}
ARCH=x86_64 PROFILE=minimal APK_BIN=apk REPO_LIST='' KEY_DIR='' EXTRA_PACKAGES=''
ALLOW_UNTRUSTED=no OUT_FILE='' DRY_RUN=no
while getopts 'P:A:a:r:k:Up:o:nh' opt; do
    case "$opt" in
        P) PROFILE=$OPTARG ;; A) APK_BIN=$OPTARG ;; a) ARCH=$OPTARG ;;
        r) check_line "$OPTARG"; REPO_LIST="$REPO_LIST
$OPTARG" ;;
        k) KEY_DIR=$OPTARG ;; U) ALLOW_UNTRUSTED=yes ;;
        p) EXTRA_PACKAGES=$OPTARG ;; o) OUT_FILE=$OPTARG ;; n) DRY_RUN=yes ;;
        h) usage; exit 0 ;; *) usage >&2; exit 1 ;;
    esac
done
shift $((OPTIND - 1))
[ "$#" -le 1 ] || die 'too many build directories'
check_arch
check_profile
load_packages
new_dir "${1:-${MKROOTFS_BUILD_DIR:-build}}"
BUILD_DIR=$(absolute_dir "${1:-${MKROOTFS_BUILD_DIR:-build}}")
ROOT_DIR=$BUILD_DIR/rootfs
mkdir -p "$ROOT_DIR"
prepare_repositories
printf '%s\n' "$PACKAGES" > "$BUILD_DIR/packages.plan"
if [ "$DRY_RUN" = yes ]; then
    msg "Dry-run rootfs plan: $BUILD_DIR"
    exit 0
fi
init_mounts
build_rootfs
if [ -n "$OUT_FILE" ]; then
    case "$OUT_FILE" in *.tar.zst) ;; *) die 'rootfs archive must end in .tar.zst' ;; esac
    case "$OUT_FILE" in -*) die 'output filename must not start with -' ;; esac
    [ ! -e "$OUT_FILE" ] && [ ! -L "$OUT_FILE" ] || die "output exists: $OUT_FILE"
    need tar
    need zstd
    tar -cpf "$BUILD_DIR/rootfs.tar" -C "$ROOT_DIR" .
    # zstd refuses an existing output, rather than truncating user data.
    zstd -q -T0 -3 "$BUILD_DIR/rootfs.tar" -o "$OUT_FILE"
    rm -f "$BUILD_DIR/rootfs.tar"
fi
msg "Successfully prepared $ROOT_DIR"
