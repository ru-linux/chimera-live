"""Unprivileged contract tests. RUN_IMAGE_TESTS=1 requires the real image tools.

Fake apk/chroot/mount/Limine host commands below are test doubles, never used
by production or dry-run builds. The resulting fixture ISO is NOT an OS image.
"""
import os
import pathlib
import shlex
import shutil
import subprocess
import struct
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_limine import validate


def run(*args, ok=True, env=None):
    result = subprocess.run(list(map(str, args)), cwd=ROOT, env=env, text=True, capture_output=True)
    if ok and result.returncode:
        raise AssertionError(f"{args}: {result.returncode}\n{result.stdout}\n{result.stderr}")
    if not ok and not result.returncode:
        raise AssertionError(f"unexpected success: {args}")
    return result


def put(path, text, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if executable:
        path.chmod(0o755)


def iso_boot_platforms(path):
    """Read ISO9660/El Torito descriptors directly, independent of xorriso version."""
    with path.open("rb") as stream:
        catalog_lba = None
        label = None
        for sector in range(16, 64):
            stream.seek(sector * 2048)
            descriptor = stream.read(2048)
            if descriptor[1:6] != b"CD001":
                raise AssertionError("invalid ISO9660 descriptor")
            if descriptor[0] == 1:
                label = descriptor[40:72].rstrip(b" ")
            if descriptor[0] == 0 and descriptor[7:30].rstrip(b"\0 ") == b"EL TORITO SPECIFICATION":
                catalog_lba = struct.unpack_from("<I", descriptor, 71)[0]
            if descriptor[0] == 255:
                break
        if catalog_lba is None or label != b"RU_LINUX_LIVE":
            raise AssertionError("missing Live label or El Torito catalog")
        stream.seek(catalog_lba * 2048)
        catalog = stream.read(2048)
        if catalog[30:32] != b"\x55\xaa" or sum(struct.unpack("<16H", catalog[:32])) % 65536:
            raise AssertionError("bad El Torito validation entry")
        platforms = []
        if catalog[32] == 0x88:
            platforms.append(catalog[1])
        offset = 64
        while catalog[offset] in (0x90, 0x91):
            last = catalog[offset] == 0x91
            platform = catalog[offset + 1]
            count = struct.unpack_from("<H", catalog, offset + 2)[0]
            offset += 32
            for _ in range(count):
                if catalog[offset] == 0x88:
                    platforms.append(platform)
                offset += 32
            if last:
                break
        return platforms


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ru-linux-test-")
        self.addCleanup(self.temp.cleanup)
        self.t = pathlib.Path(self.temp.name)
        self.assets = self.t / "assets"
        # Aligned opaque payloads, not actual bootloader binaries.
        for asset in ("BOOTX64.EFI", "limine-uefi-cd.bin", "limine-bios.sys", "limine-bios-cd.bin"):
            put(self.assets / asset, "fixture\n" * 1024)
        self.env = os.environ.copy()
        self.bin = self.t / "bin"
        self.bin.mkdir()
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]

    def live(self, *args, ok=True, name="build"):
        return run("dash", ROOT / "mklive.sh", "-L", self.assets, "-l", "true", *args,
                   self.t / name, ok=ok, env=self.env)

    def rootfs(self, *args, ok=True, name="build"):
        return run("dash", ROOT / "mkrootfs.sh", *args, self.t / name, ok=ok, env=self.env)

    def shell(self, body, ok=True):
        return run("dash", "-eu", "-c", '. ./lib.sh; . ./lib/rootfs.sh; . ./lib/initramfs.sh; ' + body,
                   ok=ok, env=self.env)


class Plans(Sandbox):
    def test_minimal_layout(self):
        self.live("-n")
        image = self.t / "build/image"
        validate(image, "minimal")
        self.assertTrue((image / "DRY-RUN.txt").is_file())
        packages = (self.t / "build/packages.plan").read_text().split()
        for package in ("linux", "dinit", "dinit-chimera", "chimerautils", "dash", "apk-tools",
                        "dhcpcd", "ru-linux-base-settings"):
            self.assertIn(package, packages)
        for package in ("gnome", "plasma-desktop", "cage", "cachyos-calamares"):
            self.assertNotIn(package, packages)
        self.assertFalse(list(self.t.glob("*.iso")))

    def test_installer_layout(self):
        self.live("-n", "-P", "installer")
        validate(self.t / "build/image", "installer")
        packages = (self.t / "build/packages.plan").read_text().split()
        self.assertIn("cage", packages)
        self.assertIn("cachyos-calamares", packages)
        self.assertNotIn("gnome", packages)

    def test_mirror_contract(self):
        self.rootfs("-n")
        repos = (self.t / "build/repositories").read_text()
        self.assertIn("ru_linux_mirror=https://repo.ru-linux.ru", repos)
        self.assertIn("ru_linux_branch=x86-64-v3", repos)
        self.assertIn("v3 ${ru_linux_mirror}/${ru_linux_branch} base core desktop", repos)

    def test_local_flat_and_arch_indexes(self):
        flat = self.t / "flat"
        arch = self.t / "arch/x86_64"
        put(flat / "Packages.adb", "ADB fixture")
        put(arch / "Packages.adb", "ADB fixture")
        self.rootfs("-n", "-r", flat, "-r", arch.parent, "-r", "file://" + str(arch / "Packages.adb"))
        self.assertEqual((self.t / "build/repositories").read_text().splitlines(), [
            f"ndx {flat}/Packages.adb", f"ndx {arch}/Packages.adb", f"ndx {arch}/Packages.adb"])

    def test_reject_multiline_and_empty_repository(self):
        for repository in ("", "https://example.test/repo\nhttps://evil.test/repo"):
            with self.subTest(repository=repository):
                self.rootfs("-n", "-r", repository, ok=False)
                self.assertFalse((self.t / "build").exists())

    def test_package_globs_are_rejected_not_expanded(self):
        self.rootfs("-n", "-p", "*", ok=False)

    def test_remote_components_and_index(self):
        self.rootfs("-n", "-r", "https://repo.ru-linux.ru/x86-64-v3/base",
                    "-r", "https://example.test/Packages.adb")
        self.assertEqual((self.t / "build/repositories").read_text().splitlines(), [
            "v3 https://repo.ru-linux.ru/x86-64-v3/base", "ndx https://example.test/Packages.adb"])

    def test_reject_missing_index(self):
        self.rootfs("-n", "-r", self.t, ok=False)

    def test_reject_whitespace_repository(self):
        self.rootfs("-n", "-r", "https://example.test/repo bad", ok=False)

    def test_reject_unsupported_repository_scheme(self):
        self.rootfs("-n", "-r", "http://example.test/repo", ok=False)

    def test_reject_legacy_architectures(self):
        for arch in ("aarch64", "ppc64le", "riscv64", "i686"):
            with self.subTest(arch=arch):
                self.live("-n", "-a", arch, ok=False)
                self.assertFalse((self.t / "build").exists())

    def test_reject_unknown_profile(self):
        self.live("-n", "-P", "gnome", ok=False)

    def test_reject_job_count(self):
        for jobs in ("0", "-1", "two", ""):
            with self.subTest(jobs=jobs):
                self.live("-n", "-j", jobs, ok=False)

    def test_reject_config_injection(self):
        self.live("-n", "-c", "quiet\n    protocol: efi", ok=False)

    def test_shell_metacharacters_are_data(self):
        marker = self.t / "injected"
        cmdline = f"test=$(touch {marker})&percent=%value"
        self.live("-n", "-c", cmdline)
        self.assertFalse(marker.exists())
        self.assertIn(cmdline, (self.t / "build/image/boot/limine/limine.conf").read_text())

    def test_no_existing_directory_overwrite(self):
        self.live("-n")
        put(self.t / "build/keep", "keep")
        self.live("-n", ok=False)
        self.assertEqual((self.t / "build/keep").read_text(), "keep")

    def test_hybrid_requires_bios(self):
        (self.assets / "limine-bios.sys").unlink()
        result = self.live("-n", ok=False)
        self.assertIn("hybrid ISO requires", result.stderr)
        self.live("-n", "-u")
        validate(self.t / "build/image", "minimal")
        self.assertFalse((self.t / "build/image/boot/limine/limine-bios.sys").exists())

    def test_no_efi_fallback_to_other_arch(self):
        (self.assets / "BOOTX64.EFI").unlink()
        put(self.assets / "BOOTIA32.EFI", "wrong architecture")
        self.live("-n", "-u", ok=False)

    def test_wrapper_and_release(self):
        for wrapper in ("mklive-image.sh", "make-release.sh"):
            run("dash", ROOT / wrapper, "--", "-n", "-L", self.assets, "-l", "true",
                self.t / wrapper, env=self.env)
            validate(self.t / wrapper / "image", "minimal")

    def test_mount_backend_overrides_all_initramfs_entrypoints(self):
        result = self.shell('run_scripts() { printf "%s\\n" "$1"; }; '
                            '. ./initramfs-tools/scripts/live; '
                            'mount_top; mount_premount; mount_bottom')
        self.assertEqual(result.stdout.splitlines(), [
            "/scripts/live-top", "/scripts/live-premount", "/scripts/live-bottom"])

    def test_missing_trusted_keys(self):
        self.shell(f'ROOT_DIR={shlex.quote(str(self.t / "root"))}; KEY_DIR=; prepare_keys', ok=False)

    def test_signature_verification_opt_in(self):
        put(self.bin / "apk", '#!/bin/sh\nprintf "%s\\n" "$@"\n', True)
        common = 'APK_BIN=apk; ROOT_DIR=/example; REPOSITORIES=/repo; '
        verified = self.shell(common + 'ALLOW_UNTRUSTED=no; run_apk add dinit')
        self.assertNotIn("--allow-untrusted", verified.stdout)
        unsigned = self.shell(common + 'ALLOW_UNTRUSTED=yes; run_apk add dinit')
        self.assertIn("--allow-untrusted", unsigned.stdout)
        self.assertIn("--repositories-file\n/repo", verified.stdout)

    def test_validator_rejects_missing_kernel(self):
        self.live("-n")
        image = self.t / "build/image"
        (image / "boot/vmlinuz-ru-linux").unlink()
        with self.assertRaises(ValueError):
            validate(image, "minimal")

    def test_validator_rejects_legacy_key(self):
        self.live("-n")
        image = self.t / "build/image"
        conf = image / "boot/limine/limine.conf"
        conf.write_text(conf.read_text().replace("protocol: linux", "PROTOCOL=linux"))
        with self.assertRaises(ValueError):
            validate(image, "minimal")

    def test_real_limine_parser(self):
        source = os.environ.get("LIMINE_SOURCE")
        if not source:
            self.skipTest("set LIMINE_SOURCE to test the actual ru-linux/Limine parser")
        source = pathlib.Path(source).resolve() / "common/lib/config.c"
        parser = source.read_text()
        start = parser.index("#define MAX_MENU_NESTING")
        put(self.t / "limine-config-slice.c", parser[start:])
        run(os.environ.get("CC", "cc"), "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function",
            "-I" + str(self.t), ROOT / "tests/limine-parser.c", "-o", self.t / "parser", env=self.env)
        self.live("-n")
        result = run(self.t / "parser", self.t / "build/image/boot/limine/limine.conf", env=self.env)
        expected = ["global timeout: 2", "global default_entry: 1", "global interface_branding: ru-linux",
                    "entry[0]: ru-linux Live (minimal)", "  protocol: linux",
                    "  kernel_path: boot():/boot/vmlinuz-ru-linux", "  module_path: boot():/boot/initramfs",
                    "  cmdline: boot=live live-label=RU_LINUX_LIVE quiet loglevel=3 nowatchdog"]
        self.assertEqual(result.stdout.strip().splitlines(), expected)


class RealArchiveTests(Sandbox):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("RUN_IMAGE_TESTS") != "1":
            raise unittest.SkipTest("set RUN_IMAGE_TESTS=1 for required real cpio/zstd/squashfs/xorriso tests")
        for tool in ("cpio", "zstd", "mksquashfs", "unsquashfs", "xorriso"):
            if not shutil.which(tool):
                raise AssertionError(f"RUN_IMAGE_TESTS=1 requires {tool}")

    def fixture_initramfs(self):
        self.env["STAGE"] = str(self.t)
        main = self.t / "unpacked/main"
        early = self.t / "unpacked/early"
        put(main / "init", "#!/bin/sh\nexec /bin/sh\n", True)
        put(main / "etc/ld.so.preload", "/usr/lib/libmimalloc.so\n")
        put(main / "usr/lib/libmimalloc.so.2", "unsafe allocator")
        (main / "usr/lib/libmimalloc.so").symlink_to("libmimalloc.so.2")
        put(early / "kernel/x86/microcode/GenuineIntel.bin", "microcode fixture\n" * 1024)
        put(early / "etc/ld.so.preload", "also forbidden in early archive")
        self.shell('BUILD_DIR=$STAGE; pack_cpio "$STAGE/unpacked/early" "$STAGE/early-raw.cpio"; '
                   'pack_cpio "$STAGE/unpacked/main" "$STAGE/main-raw.cpio"; '
                   'zstd -q -T0 -3 -c "$STAGE/main-raw.cpio" > "$STAGE/main-raw.zst"; '
                   'cat "$STAGE/early-raw.cpio" "$STAGE/main-raw.zst" > "$STAGE/fixture-initramfs"')
        return self.t / "fixture-initramfs"

    def test_repack_scrubs_all_archives_and_preserves_microcode(self):
        archive = self.fixture_initramfs()
        self.env["ARCHIVE"] = str(archive)
        self.shell('BUILD_DIR=$STAGE; unpack_initramfs "$ARCHIVE" "$STAGE/input"; '
                   'repack_initramfs "$STAGE/input" "$STAGE/final-initramfs"')
        audit = self.t / "initramfs-audit"
        self.assertTrue((audit / "main/init").is_file())
        self.assertEqual((audit / "early/kernel/x86/microcode/GenuineIntel.bin").read_text(), "microcode fixture\n" * 1024)
        self.assertFalse(list(audit.rglob("ld.so.preload")))
        self.assertFalse(list(audit.rglob("libmimalloc.so*")))
        data = (self.t / "final-initramfs").read_bytes()
        self.assertTrue(data.startswith(b"070701"))
        self.assertIn(bytes.fromhex("28b52ffd"), data)

    def test_reject_truncated_initramfs(self):
        self.env["STAGE"] = str(self.t)
        put(self.t / "truncated", "070701bad")
        self.shell('BUILD_DIR=$STAGE; unpack_initramfs "$STAGE/truncated" "$STAGE/out"', ok=False)

    def prepare_fake_package_tools(self):
        archive = self.fixture_initramfs()
        self.env["INITRD_FIXTURE"] = str(archive)
        fixture = self.t / "packages"
        for service in ("zram-setup", "dhcpcd", "iwd"):
            put(fixture / f"etc/dinit.d/{service}", "type = internal\n")
        for prefix in ("etc", "usr/lib"):
            boot = fixture / prefix / "dinit.d/boot.d"
            boot.mkdir(parents=True, exist_ok=True)
            (boot / "zram-device@zram0").symlink_to("../zram-device")
        put(fixture / "etc/ld.so.preload", "/usr/lib/libmimalloc.so\n")
        put(fixture / "usr/lib/libmimalloc.so", "root allocator must remain")
        put(fixture / "usr/lib/modules/6.12-ru-linux/vmlinuz", "test kernel, not bootable")
        config = "\n".join("CONFIG_" + s + "=y" for s in (
            "BLK_DEV_INITRD", "RD_ZSTD", "SQUASHFS_ZSTD", "BLK_DEV_LOOP", "SQUASHFS", "OVERLAY_FS", "ISO9660_FS"))
        put(fixture / "usr/lib/modules/6.12-ru-linux/config", config + "\n")
        self.env["PACKAGE_FIXTURE"] = str(fixture)
        self.env["CALL_LOG"] = str(self.t / "calls")
        put(self.t / "keys/test.pub", "not a signing key; used only with fake apk")
        scripts = {
            "id": 'printf "0\\n"',
            "mount": 'printf "mount %s\\n" "$*" >> "$CALL_LOG"',
            "umount": 'printf "umount %s\\n" "$*" >> "$CALL_LOG"',
            "apk": '''if [ "$1" = --version ]; then printf 'apk-tools 3.0.0, compiled for x86_64.\\n'; exit; fi
root=
while [ "$#" -gt 0 ]; do
    case "$1" in --root) root=$2; shift 2 ;; *) shift ;; esac
done
cp -R "$PACKAGE_FIXTURE/." "$root/"
''',
            "chroot": '''root=$1; shift
case "$1" in
    /usr/bin/chpasswd) cat > /dev/null ;;
    /usr/bin/mkinitramfs)
        [ ! -e "$root/etc/ld.so.preload" ] || exit 55
        [ "${FAIL_INITRAMFS:-no}" != yes ] || exit 56
        cp "$INITRD_FIXTURE" "$root/tmp/ru-linux-live.cpio"
        ;;
    *) exit 57 ;;
esac
''',
            "limine-test": '''[ "$1" = bios-install ] && [ -s "$2" ] || exit 58
printf 'bios-install\\n' >> "$CALL_LOG"
[ "${FAIL_BIOS:-no}" != yes ]
''',
        }
        for name, body in scripts.items():
            put(self.bin / name, "#!/bin/sh\nset -eu\n" + body + "\n", True)

    def build_fixture_iso(self, *args, ok=True, name="iso-build"):
        return self.live("-l", "limine-test", "-k", self.t / "keys", "-j", "2",
                         "-o", self.t / "fixture.iso", *args, ok=ok, name=name)

    def test_fixture_iso_real_zstd_squashfs_and_el_torito(self):
        self.prepare_fake_package_tools()
        self.build_fixture_iso()
        image = self.t / "iso-build/image"
        validate(image, "minimal")
        root = self.t / "iso-build/rootfs"
        self.assertEqual((root / "etc/ld.so.preload").read_text(), "/usr/lib/libmimalloc.so\n")
        self.assertTrue((root / "usr/lib/libmimalloc.so").is_file())
        self.assertIn("root:x:0:0:root:/root:/bin/sh", (root / "etc/passwd").read_text())
        self.assertEqual((root / "etc/shadow").stat().st_mode & 0o777, 0o600)
        self.assertEqual((root / "root").stat().st_mode & 0o777, 0o700)
        self.assertFalse((root / "etc/dinit.d/boot.d/zram-device@zram0").is_symlink())
        self.assertFalse((root / "usr/lib/dinit.d/boot.d/zram-device@zram0").is_symlink())
        self.assertTrue((root / "etc/dinit.d/boot.d/zram-setup").is_symlink())
        squash = run("unsquashfs", "-s", image / "live/filesystem.squashfs", env=self.env)
        self.assertIn("Compression zstd", squash.stdout)
        iso = self.t / "fixture.iso"
        self.assertEqual(iso.stat().st_mode & 0o777, 0o644)
        self.assertEqual(iso_boot_platforms(iso), [0x00, 0xEF])
        self.assertIn("bios-install", (self.t / "calls").read_text())
        extraction = self.t / "extracted"
        run("xorriso", "-osirrox", "on", "-indev", iso, "-extract", "/", extraction, env=self.env)
        validate(extraction, "minimal")

    def test_failed_initramfs_restores_preload_and_unmounts(self):
        self.prepare_fake_package_tools()
        self.env["FAIL_INITRAMFS"] = "yes"
        self.build_fixture_iso(ok=False)
        root = self.t / "iso-build/rootfs"
        self.assertEqual((root / "etc/ld.so.preload").read_text(), "/usr/lib/libmimalloc.so\n")
        self.assertFalse((self.t / "fixture.iso").exists())
        self.assertIn("umount", (self.t / "calls").read_text())

    def test_failed_bios_install_does_not_publish(self):
        self.prepare_fake_package_tools()
        self.env["FAIL_BIOS"] = "yes"
        self.build_fixture_iso(ok=False)
        self.assertFalse((self.t / "fixture.iso").exists())
        self.assertFalse(list(self.t.glob("fixture.iso.tmp.*")))

    def test_uefi_only_image_has_no_bios_entry(self):
        self.prepare_fake_package_tools()
        self.build_fixture_iso("-u")
        self.assertEqual(iso_boot_platforms(self.t / "fixture.iso"), [0xEF])

    def test_existing_iso_is_not_overwritten(self):
        self.prepare_fake_package_tools()
        put(self.t / "fixture.iso", "keep existing ISO")
        self.build_fixture_iso(ok=False)
        self.assertEqual((self.t / "fixture.iso").read_text(), "keep existing ISO")

    def test_installer_service_without_full_desktop(self):
        self.prepare_fake_package_tools()
        self.build_fixture_iso("-P", "installer")
        root = self.t / "iso-build/rootfs"
        self.assertTrue((root / "etc/dinit.d/boot.d/installer-kiosk").is_symlink())
        self.assertIn("exec cage -- calamares", (root / "usr/libexec/ru-linux-installer").read_text())
        self.assertFalse((root / "etc/dinit.d/boot.d/live-console").exists())


class RealApkTests(Sandbox):
    def test_signed_apkv3_flat_repository_installation(self):
        apk = os.environ.get("REAL_APK")
        if not apk:
            self.skipTest("set REAL_APK to test signed Packages.adb with ru-linux/apk-tools")
        apk = str(pathlib.Path(apk).resolve())
        run(apk, "--version", env=self.env)
        payload = self.t / "payload"
        put(payload / "usr/share/ru-live-test/payload", "signed APKv3 payload\n")
        key = self.t / "test.key"
        pub = self.t / "keys/test.pub"
        pub.parent.mkdir()
        run("openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", key, env=self.env)
        run("openssl", "pkey", "-in", key, "-pubout", "-out", pub, env=self.env)
        repo = self.t / "repo"
        repo.mkdir()
        package = repo / "ru-live-test-1.0-r0.apk"
        run(apk, "mkpkg", "--compression", "zstd:3", "--files", payload, "--output", package,
            "--info", "name:ru-live-test", "--info", "version:1.0-r0", "--info", "arch:x86_64",
            "--info", "description:Live generator test package", "--info", "license:BSD-2-Clause",
            "--sign-key", key, env=self.env)
        run(apk, "mkndx", "--keys-dir", pub.parent, "--compression", "zstd:3", "--sign-key", key,
            "--output", repo / "Packages.adb", package, env=self.env)
        self.env["APK_TEST_BIN"] = apk
        self.env["STAGE"] = str(self.t)
        usermode = "--usermode" if os.getuid() else ""
        setup = ('BUILD_DIR=$STAGE; ROOT_DIR=$STAGE/target; KEY_DIR=$STAGE/keys; '
                 'APK_BIN=$APK_TEST_BIN; ALLOW_UNTRUSTED=no; REPO_LIST=$STAGE/repo; '
                 'mkdir -p "$ROOT_DIR"; prepare_repositories; prepare_keys; ')
        self.shell(setup + f'run_apk --initdb --force-no-chroot --no-scripts add {usermode} ru-live-test')
        self.assertEqual((self.t / "target/usr/share/ru-live-test/payload").read_text(), "signed APKv3 payload\n")
        # Trust must not be silently disabled by our wrapper.
        self.shell(setup.replace("ROOT_DIR=$STAGE/target", "ROOT_DIR=$STAGE/untrusted")
                   .replace("prepare_keys;", "mkdir -p \"$ROOT_DIR/etc/apk/keys\";")
                   + f'run_apk --initdb --force-no-chroot --no-scripts add {usermode} ru-live-test', ok=False)
