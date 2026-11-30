#!/usr/bin/env python3
"""Strict validator for this generator's Live menu (not a general Limine parser)."""
import pathlib
import sys


def validate(image, profile):
    image = pathlib.Path(image)
    lines = (image / "boot/limine/limine.conf").read_text().splitlines()
    entries = []
    global_options = {}
    current = global_options
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("/"):
            current = {"title": line[1:]}
            entries.append(current)
            continue
        key, separator, value = line.partition(":")
        if not separator or key in current:
            raise ValueError(f"invalid/duplicate Limine option: {line}")
        current[key] = value.strip()
    if global_options != {"timeout": "2", "default_entry": "1", "interface_branding": "ru-linux"}:
        raise ValueError(f"unexpected globals: {global_options}")
    if len(entries) != 1:
        raise ValueError("exactly one Live entry required")
    entry = entries[0]
    expected = {
        "title": f"ru-linux Live ({profile})",
        "protocol": "linux",
        "kernel_path": "boot():/boot/vmlinuz-ru-linux",
        "module_path": "boot():/boot/initramfs",
    }
    if set(entry) != set(expected) | {"cmdline"}:
        raise ValueError(f"unexpected entry keys: {entry.keys()}")
    for key, value in expected.items():
        if entry[key] != value:
            raise ValueError(f"incorrect {key}: {entry[key]}")
    required_cmdline = "boot=live live-label=RU_LINUX_LIVE quiet loglevel=3 nowatchdog"
    if not (entry["cmdline"] == required_cmdline or entry["cmdline"].startswith(required_cmdline + " ")):
        raise ValueError("missing Live kernel arguments")
    for key in ("kernel_path", "module_path"):
        path = image / entry[key].removeprefix("boot():/")
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"referenced file missing: {path}")
    for relative in ("EFI/BOOT/BOOTX64.EFI", "boot/limine/limine-uefi-cd.bin", "live/filesystem.squashfs"):
        if not (image / relative).is_file() or not (image / relative).stat().st_size:
            raise ValueError(f"ISO payload missing: {relative}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[2] not in ("minimal", "installer"):
        sys.exit("usage: check_limine.py ISO_TREE minimal|installer")
    try:
        validate(sys.argv[1], sys.argv[2])
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    print("PASS: Live Limine configuration and referenced ISO files")
