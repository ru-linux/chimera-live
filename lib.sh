#!/bin/sh
# Shared POSIX helpers for ru-linux Live-ISO tools. License: BSD-2-Clause.

umask 022
export LC_ALL=C

msg() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "required tool not found: $1"; }

check_arch() {
    [ "$ARCH" = x86_64 ] || die "only x86_64 is supported (got $ARCH)"
}

check_profile() {
    case "$PROFILE" in
        minimal|installer) ;;
        *) die "unknown profile: $PROFILE (expected minimal or installer)" ;;
    esac
}

check_line() {
    # apk repository grammar has no quoting. Reject rather than split paths.
    case "$1" in
        ''|*[![:graph:]]*|*'$'*|*'#'*) die "invalid repository value: $1" ;;
    esac
}

new_dir() {
    case "$1" in -*) die "directory must not start with '-': $1" ;; esac
    [ ! -e "$1" ] && [ ! -L "$1" ] || die "directory already exists: $1"
    mkdir -p "$1"
}

absolute_dir() { (cd "$1" && pwd -P); }

# Only unmount filesystems actually mounted by this invocation. Never recurse
# into user-supplied directories and never conceal an unmount failure.
unmount_root() {
    for fs in sys proc dev; do
        case "$fs" in
            sys) active=$MOUNT_SYS ;;
            proc) active=$MOUNT_PROC ;;
            dev) active=$MOUNT_DEV ;;
        esac
        if [ "$active" = yes ]; then
            umount "$ROOT_DIR/$fs" || return 1
            case "$fs" in
                sys) MOUNT_SYS=no ;;
                proc) MOUNT_PROC=no ;;
                dev) MOUNT_DEV=no ;;
            esac
        fi
    done
}

cleanup() {
    status=$?
    trap - 0
    if [ "${OUTPUT_RESERVED:-no}" = yes ] && [ "${ISO_PUBLISHED:-no}" != yes ]; then
        rm -f "$OUT_FILE"
    fi
    if [ -n "${ISO_TEMP:-}" ]; then rm -f "$ISO_TEMP"; fi
    if ! unmount_root; then
        printf 'ERROR: mounted filesystems remain under %s\n' "$ROOT_DIR" >&2
        status=1
    fi
    exit "$status"
}

init_mounts() {
    MOUNT_SYS=no MOUNT_PROC=no MOUNT_DEV=no
    trap cleanup 0
    trap 'exit 130' INT
    trap 'exit 143' TERM
}

mount_root() {
    mkdir -p "$ROOT_DIR/dev" "$ROOT_DIR/proc" "$ROOT_DIR/sys"
    mount -t devtmpfs devtmpfs "$ROOT_DIR/dev"
    MOUNT_DEV=yes
    mount -t proc proc "$ROOT_DIR/proc"
    MOUNT_PROC=yes
    mount -t sysfs sysfs "$ROOT_DIR/sys"
    MOUNT_SYS=yes
}

load_packages() {
    PACKAGES=
    while IFS= read -r package || [ -n "$package" ]; do
        case "$package" in ''|'#'*) continue ;; esac
        case "$package" in *[!a-zA-Z0-9+_.-]*) die "invalid package: $package" ;; esac
        PACKAGES="$PACKAGES $package"
    done < "$SCRIPT_DIR/profiles/minimal.packages"
    if [ "$PROFILE" = installer ]; then
        while IFS= read -r package || [ -n "$package" ]; do
            case "$package" in ''|'#'*) continue ;; esac
            case "$package" in *[!a-zA-Z0-9+_.-]*) die "invalid package: $package" ;; esac
            PACKAGES="$PACKAGES $package"
        done < "$SCRIPT_DIR/profiles/installer.packages"
    fi
    case $- in *f*) glob_was_disabled=yes ;; *) glob_was_disabled=no; set -f ;; esac
    for package in $EXTRA_PACKAGES; do
        case "$package" in *[!a-zA-Z0-9+_.-]*) die "invalid package: $package" ;; esac
        PACKAGES="$PACKAGES $package"
    done
    if [ "$glob_was_disabled" = no ]; then set +f; fi
}
