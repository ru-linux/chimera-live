#!/bin/sh
# ru-linux x86_64 Live-ISO builder. License: GPL-3.0-or-later.
set -eu
SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
# shellcheck source=lib/rootfs.sh
. "$SCRIPT_DIR/lib/rootfs.sh"
# shellcheck source=lib/boot.sh
. "$SCRIPT_DIR/lib/boot.sh"
# shellcheck source=lib/initramfs.sh
. "$SCRIPT_DIR/lib/initramfs.sh"

usage() {
    cat <<EOF
Usage: $0 [options] [new-build-directory]
  -P PROFILE  minimal (default) or installer (Stage 6 scaffold)
  -A APK      apk-tools 3.x executable (default: apk)
  -a ARCH     only x86_64 is accepted
  -r REPO     local directory/Packages.adb or HTTPS component URL; repeatable
              default: ru-linux/settings mirror (base, core, desktop)
  -k DIR      trusted ru-linux public keys (*.pub), required for real builds
  -U          allow unsigned development repositories (explicit opt-in)
  -L DIR      ru-linux/Limine asset directory (default: /usr/share/limine)
  -l TOOL     matching Limine host utility (default: limine)
  -u          explicitly UEFI only (default: require hybrid BIOS + UEFI)
  -K VERSION  kernel module version (autodetect only if exactly one installed)
  -p PACKAGES extra package names, space-separated
  -c CMDLINE  extra kernel arguments (one line)
  -j JOBS     squashfs worker count (default: online CPU count)
  -o FILE     new output ISO (default: ru-linux-x86_64-PROFILE-DATE.iso)
  -n          dry run: layout/config/plan only, no root/mount/apk/ISO needed
  -h          help
EOF
}

ARCH=x86_64 PROFILE=minimal APK_BIN=apk REPO_LIST='' KEY_DIR='' EXTRA_PACKAGES=''
ALLOW_UNTRUSTED=no LIMINE_DIR=/usr/share/limine LIMINE_BIN=limine
BOOT_MODE=hybrid CMDLINE='' KERNVER='' OUT_FILE='' DRY_RUN=no
JOBS=$(getconf _NPROCESSORS_ONLN)
while getopts 'P:A:a:r:k:UL:l:uK:p:c:j:o:nh' opt; do
    case "$opt" in
        P) PROFILE=$OPTARG ;; A) APK_BIN=$OPTARG ;; a) ARCH=$OPTARG ;;
        r) check_line "$OPTARG"; REPO_LIST="$REPO_LIST
$OPTARG" ;;
        k) KEY_DIR=$OPTARG ;; U) ALLOW_UNTRUSTED=yes ;;
        L) LIMINE_DIR=$OPTARG ;; l) LIMINE_BIN=$OPTARG ;; u) BOOT_MODE=uefi ;;
        K) KERNVER=$OPTARG ;; p) EXTRA_PACKAGES=$OPTARG ;; c) CMDLINE=$OPTARG ;;
        j) JOBS=$OPTARG ;; o) OUT_FILE=$OPTARG ;; n) DRY_RUN=yes ;;
        h) usage; exit 0 ;; *) usage >&2; exit 1 ;;
    esac
done
shift $((OPTIND - 1))
[ "$#" -le 1 ] || die 'too many build directories'
check_arch
check_profile
case "$JOBS" in ''|*[!0-9]*|0) die 'JOBS must be a positive integer' ;; esac
case "$CMDLINE" in *[![:print:]]*) die 'kernel arguments must be one printable line' ;; esac
load_packages
check_limine
new_dir "${1:-${MKLIVE_BUILD_DIR:-build}}"
BUILD_DIR=$(absolute_dir "${1:-${MKLIVE_BUILD_DIR:-build}}")
ROOT_DIR=$BUILD_DIR/rootfs IMAGE_DIR=$BUILD_DIR/image
mkdir -p "$ROOT_DIR"
prepare_repositories
prepare_boot
printf '%s\n' "$PACKAGES" > "$BUILD_DIR/packages.plan"
if [ "$DRY_RUN" = yes ]; then
    for file in boot/vmlinuz-ru-linux boot/initramfs live/filesystem.squashfs; do
        printf 'DRY RUN placeholder: %s\n' "$file" > "$IMAGE_DIR/$file"
    done
    printf '%s\n' 'DRY RUN ONLY: this tree is not bootable; no ISO was produced.' > "$IMAGE_DIR/DRY-RUN.txt"
    msg "Dry-run layout: $IMAGE_DIR ($BOOT_MODE, $PROFILE)"
    exit 0
fi
for tool in chroot mount umount cpio zstd mksquashfs xorriso; do need "$tool"; done
OUT_FILE=${OUT_FILE:-ru-linux-x86_64-$PROFILE-$(date '+%Y%m%d').iso}
case "$OUT_FILE" in -*) die 'output filename must not start with -' ;; esac
[ ! -e "$OUT_FILE" ] && [ ! -L "$OUT_FILE" ] || die "output exists: $OUT_FILE"
# Refuse overwriting a racing destination, including broken symlinks.
init_mounts
(set -C; : > "$OUT_FILE") || die "cannot reserve output: $OUT_FILE"
OUTPUT_RESERVED=yes
ISO_TEMP=$(mktemp "$OUT_FILE.tmp.XXXXXX")
build_rootfs
select_kernel
mount_root
build_initramfs
unmount_root || die 'cannot squash mounted pseudo-filesystems'
mksquashfs "$ROOT_DIR" "$IMAGE_DIR/live/filesystem.squashfs" \
    -noappend -comp zstd -Xcompression-level 3 -processors "$JOBS"
make_iso
ISO_PUBLISHED=yes
msg "Successfully generated $OUT_FILE ($BOOT_MODE, $PROFILE)"
