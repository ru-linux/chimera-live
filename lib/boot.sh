#!/bin/sh
# Limine 8.x+ ISO layout. Assets must come from ru-linux/Limine.

check_limine() {
    for asset in BOOTX64.EFI limine-uefi-cd.bin; do
        [ -s "$LIMINE_DIR/$asset" ] || die "missing Limine asset: $LIMINE_DIR/$asset"
    done
    if [ "$BOOT_MODE" = hybrid ]; then
        for asset in limine-bios.sys limine-bios-cd.bin; do
            [ -s "$LIMINE_DIR/$asset" ] ||
                die "hybrid ISO requires $asset; rebuild ru-linux/Limine with BIOS enabled or explicitly select -u (UEFI only)"
        done
        need "$LIMINE_BIN"
    fi
}

prepare_boot() {
    mkdir -p "$IMAGE_DIR/boot/limine" "$IMAGE_DIR/EFI/BOOT" "$IMAGE_DIR/live"
    cp "$LIMINE_DIR/BOOTX64.EFI" "$IMAGE_DIR/EFI/BOOT/BOOTX64.EFI"
    cp "$LIMINE_DIR/limine-uefi-cd.bin" "$IMAGE_DIR/boot/limine/limine-uefi-cd.bin"
    if [ "$BOOT_MODE" = hybrid ]; then
        cp "$LIMINE_DIR/limine-bios.sys" "$IMAGE_DIR/boot/limine/limine-bios.sys"
        cp "$LIMINE_DIR/limine-bios-cd.bin" "$IMAGE_DIR/boot/limine/limine-bios-cd.bin"
    fi
    # No sed interpolation: command-line metacharacters are data, not code.
    # Newlines are rejected by the CLI to prevent config injection.
    cat > "$IMAGE_DIR/boot/limine/limine.conf" <<EOF
# Generated ru-linux Live configuration, not the installed-system menu.
timeout: 2
default_entry: 1
interface_branding: ru-linux

/ru-linux Live ($PROFILE)
    protocol: linux
    kernel_path: boot():/boot/vmlinuz-ru-linux
    module_path: boot():/boot/initramfs
    cmdline: boot=live live-label=RU_LINUX_LIVE quiet loglevel=3 nowatchdog $CMDLINE
EOF
}

make_iso() {
    # Write beside the final output, publish only after xorriso AND bios-install
    # succeed. noclobber in the caller protects an existing destination.
    if [ "$BOOT_MODE" = hybrid ]; then
        xorriso -as mkisofs -R -J -iso-level 3 -V RU_LINUX_LIVE \
            -b boot/limine/limine-bios-cd.bin \
            -no-emul-boot -boot-load-size 4 -boot-info-table \
            -eltorito-alt-boot -e boot/limine/limine-uefi-cd.bin \
            -no-emul-boot -efi-boot-part --efi-boot-image \
            --protective-msdos-label -o "$ISO_TEMP" "$IMAGE_DIR"
        "$LIMINE_BIN" bios-install "$ISO_TEMP"
    else
        xorriso -as mkisofs -R -J -iso-level 3 -V RU_LINUX_LIVE \
            -e boot/limine/limine-uefi-cd.bin -no-emul-boot \
            -efi-boot-part --efi-boot-image --protective-msdos-label \
            -o "$ISO_TEMP" "$IMAGE_DIR"
    fi
    chmod 644 "$ISO_TEMP"
    mv "$ISO_TEMP" "$OUT_FILE"
}
