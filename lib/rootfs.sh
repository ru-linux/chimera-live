#!/bin/sh
# APKv3 root filesystem preparation. License: BSD-2-Clause.

prepare_repositories() {
    REPOSITORIES=$BUILD_DIR/repositories
    if [ -z "$REPO_LIST" ]; then
        cp "$SCRIPT_DIR/data/repositories" "$REPOSITORIES"
        return
    fi
    : > "$REPOSITORIES"
    printf '%s\n' "$REPO_LIST" | while IFS= read -r repo; do
        [ -n "$repo" ] || continue
        check_line "$repo"
        case "$repo" in
            https://*.adb) printf 'ndx %s\n' "$repo" ;;
            https://*) printf 'v3 %s\n' "${repo%/}" ;;
            file://*) local_repository "${repo#file://}" ;;
            *://*) die "unsupported repository scheme: $repo" ;;
            *) local_repository "$repo" ;;
        esac
    done > "$REPOSITORIES"
}

local_repository() {
    local_repo=$1
    if [ -d "$local_repo" ]; then
        local_repo=$(absolute_dir "$local_repo")
        if [ -s "$local_repo/Packages.adb" ]; then
            index=$local_repo/Packages.adb
        elif [ -s "$local_repo/x86_64/Packages.adb" ]; then
            index=$local_repo/x86_64/Packages.adb
        else
            die "no Packages.adb in $local_repo or its x86_64 subdirectory"
        fi
    else
        case "$local_repo" in
            */Packages.adb) ;;
            *) die "expected a repository directory or Packages.adb: $local_repo" ;;
        esac
        [ -s "$local_repo" ] || die "missing index: $local_repo"
        index=$(absolute_dir "$(dirname "$local_repo")")/Packages.adb
    fi
    check_line "$index"
    # builder publishes a flat repository. An explicit ndx URL avoids apk
    # appending x86_64 a second time and uses the index's package-name-spec.
    printf 'ndx %s\n' "$index"
}

run_apk() {
    if [ "$ALLOW_UNTRUSTED" = yes ]; then
        set -- --allow-untrusted "$@"
    fi
    "$APK_BIN" --root "$ROOT_DIR" --arch x86_64 \
        --repositories-file "$REPOSITORIES" --no-interactive "$@"
}

prepare_keys() {
    [ -n "$KEY_DIR" ] && [ -d "$KEY_DIR" ] || die "supply ru-linux public keys with -k DIR"
    found_key=no
    mkdir -p "$ROOT_DIR/etc/apk/keys"
    for key in "$KEY_DIR"/*.pub; do
        [ -s "$key" ] || continue
        cp "$key" "$ROOT_DIR/etc/apk/keys/"
        found_key=yes
    done
    [ "$found_key" = yes ] || die "no public keys (*.pub) in $KEY_DIR"
}

build_rootfs() {
    [ "$(id -u)" -eq 0 ] || die "rootfs installation requires root (use -n for a dry run)"
    [ "$(uname -m)" = x86_64 ] || die "native x86_64 build host required"
    need "$APK_BIN"
    case "$("$APK_BIN" --version)" in
        apk-tools\ 3.*) ;;
        *) die "apk-tools 3.x with Packages.adb support is required" ;;
    esac
    if [ "$ALLOW_UNTRUSTED" = yes ]; then
        msg 'WARNING: signature verification disabled explicitly (-U); development builds only'
    fi
    prepare_keys
    # Establish the merged-/usr layout before apk executes package scripts.
    mkdir -p "$ROOT_DIR/usr/bin" "$ROOT_DIR/usr/lib" \
        "$ROOT_DIR/etc" "$ROOT_DIR/tmp" "$ROOT_DIR/var/tmp" "$ROOT_DIR/run"
    ln -s usr/bin "$ROOT_DIR/bin"
    ln -s usr/bin "$ROOT_DIR/sbin"
    ln -s bin "$ROOT_DIR/usr/sbin"
    ln -s usr/lib "$ROOT_DIR/lib"
    ln -s usr/lib "$ROOT_DIR/lib64"
    chmod 1777 "$ROOT_DIR/tmp" "$ROOT_DIR/var/tmp"
    # A Live root needs its own locked bootstrap account database, never the
    # host's passwd/shadow. Packages may add their daemon accounts afterwards.
    printf 'root:x:0:0:root:/root:/bin/sh\n' > "$ROOT_DIR/etc/passwd"
    printf 'root:x:0:\n' > "$ROOT_DIR/etc/group"
    printf 'root:!:0:0:99999:7:::\n' > "$ROOT_DIR/etc/shadow"
    chmod 600 "$ROOT_DIR/etc/shadow"
    mkdir -p "$ROOT_DIR/root"
    chmod 700 "$ROOT_DIR/root"
    run_apk --initdb add chimerautils dash
    mount_root
    # Word splitting is intentional for the validated package names only.
    # shellcheck disable=SC2086
    run_apk add $PACKAGES
    cp "$SCRIPT_DIR/data/repositories" "$ROOT_DIR/etc/apk/repositories"
    configure_live_root
    unmount_root || die "cannot package a rootfs with mounted pseudo-filesystems"
}

enable_service() {
    service=$1
    [ -f "$ROOT_DIR/etc/dinit.d/$service" ] ||
        [ -f "$ROOT_DIR/usr/lib/dinit.d/$service" ] || die "missing dinit service: $service"
    ln -sf "../$service" "$ROOT_DIR/etc/dinit.d/boot.d/$service"
}

configure_live_root() {
    [ -s "$ROOT_DIR/etc/ld.so.preload" ] || die "ru-linux-base-settings did not install ld.so.preload"
    [ -s "$ROOT_DIR/usr/lib/libmimalloc.so" ] || die "mimalloc runtime is missing"
    mkdir -p "$ROOT_DIR/etc/dinit.d/boot.d"
    # settings owns zram0; disable both admin and vendor boot.d activation.
    for bootdir in "$ROOT_DIR/etc/dinit.d/boot.d" "$ROOT_DIR/usr/lib/dinit.d/boot.d"; do
        rm -f "$bootdir/zram-device@zram0"
    done
    enable_service zram-setup
    enable_service dhcpcd
    enable_service iwd
    if [ "$PROFILE" = minimal ]; then
        cp "$SCRIPT_DIR/data/live-console" "$ROOT_DIR/etc/dinit.d/live-console"
        enable_service live-console
    fi
    # Explicit public Live credentials; no user-derived shell evaluation.
    printf 'root:ru-linux\n' | chroot "$ROOT_DIR" /usr/bin/chpasswd
    cp "$SCRIPT_DIR/data/issue.in" "$ROOT_DIR/etc/issue"
    if [ "$PROFILE" = installer ]; then
        cp "$SCRIPT_DIR/profiles/installer/installer-kiosk" "$ROOT_DIR/etc/dinit.d/installer-kiosk"
        mkdir -p "$ROOT_DIR/usr/libexec"
        cp "$SCRIPT_DIR/profiles/installer/start-installer" "$ROOT_DIR/usr/libexec/ru-linux-installer"
        chmod 755 "$ROOT_DIR/usr/libexec/ru-linux-installer"
        enable_service installer-kiosk
    fi
}
