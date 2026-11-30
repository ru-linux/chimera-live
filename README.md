# ru-linux Live ISO

Генератор локального Live-ISO для **x86_64**, пакеты которого собраны под
**x86-64-v3**. Стек: Linux, dinit, dash, chimerautils, apk-tools **3.x**,
ru-linux-base-settings и **ru-linux/Limine 8.x+**. По умолчанию — гибридный
BIOS + UEFI ISO, пригодный для оптического носителя и записи на USB как образа.
Другие архитектуры, загрузчики, netboot, persistence и Live-десктопы не поддерживаются.

**Статус:** проверены контракты, dry-run и сборка синтетического ISO. Это не
утверждение о готовности Этапа 3: загрузка полноценной ОС в VM ещё требуется.
Профиль `installer` — каркас Этапа 6, не готовый графический установщик.
Подробный аудит и ограничения: [docs/REVISION_REPORT.md](docs/REVISION_REPORT.md).

## Требования

Для настоящей сборки нужен выделенный доверенный **Linux x86_64 build host**
с root-доступом и возможностью chroot/mount. Скрипты не скачивают и не запускают
загрузчик с GitHub: бинарники заранее собираются из `ru-linux/Limine` через
`ru-linux/builder`. Версию/происхождение бинарников обеспечивает сборочный pipeline.

На хосте:

* `/bin/sh` → dash и POSIX/FreeBSD userland (chimerautils);
* `ru-linux/apk-tools` 3.x, поддерживающий `Packages.adb`, `mkpkg`, `mkndx`;
* `xorriso`, `mksquashfs` из squashfs-tools с zstd, `zstd`, BSD `cpio` с newc;
* `mount`, `umount`, `chroot`, `dd`, `od`, `cut`, `wc`, `getconf`, `mktemp` и обычные
  файловые утилиты; для необязательного архива rootfs — `tar`;
* публичные ключи **ru-linux**, передаваемые через `-k DIR` (файлы `*.pub`);
* артефакты Limine: `BOOTX64.EFI`, `limine-uefi-cd.bin`, `limine-bios.sys`,
  `limine-bios-cd.bin`, а также **соответствующая им** хостовая утилита `limine`.

**Расхождение с текущим recipes:** `base/Limine` в изученной ветке
`arena/573830ca-recipes` отключает BIOS. Для гибридного ISO включите в рецепте
`--enable-bios --enable-bios-cd` и поставьте оба BIOS-файла плюс BIOS-capable
утилиту `limine`. Генератор намеренно откажет при их отсутствии. `-u` явно
выбирает UEFI-only, а не скрывает отсутствие BIOS-поддержки.

Профиль перечисляет **обязательства пакетного слоя**, а не создаёт отсутствующие
пакеты. В изученной ветке recipes ещё нет полного набора: в частности,
`ru-linux-base-settings`, initramfs-tools и сетевых пакетов. Для реального ISO
их нужно упаковать вместе с зависимостями. Пакеты должны предоставлять:

* merged `/usr`: `/bin`, `/sbin`, `/usr/sbin` ведут в `/usr/bin`;
* `/usr/bin/init` из dinit-chimera, `dinit`, `dash`/`sh`, `chpasswd`, `agetty`;
* службы `dhcpcd`, `iwd`, `zram-setup` и базовую boot/system цепочку dinit;
* `/usr/bin/mkinitramfs` с `-c zstd -l 3` и POSIX/BSD-совместимыми hooks;
* `/usr/lib/modules/VERSION/{vmlinuz,config,...}` (раскладка recipes/linux)
  либо `/boot/vmlinuz-ru-linux` и соответствующее дерево модулей/config;
* `CONFIG_BLK_DEV_INITRD=y`, `CONFIG_RD_ZSTD=y`, `CONFIG_SQUASHFS_ZSTD=y`,
  `CONFIG_BLK_DEV_LOOP`, `CONFIG_SQUASHFS`, `CONFIG_OVERLAY_FS`,
  `CONFIG_ISO9660_FS` = `y` или `m`, драйверы USB/NVMe/оптических устройств.

## Сборка minimal

```sh
# Из плоского репозитория builder: /srv/packages/Packages.adb + *.apk.
sudo ./mklive.sh -P minimal \
    -r /srv/packages -k /srv/ru-linux-keys \
    -L /usr/share/limine -l /usr/bin/limine \
    -j 8 -o ru-linux-minimal.iso build-minimal

# С удалённого зеркала: три компонента из контракта settings.
sudo ./mklive.sh -P minimal -k /srv/ru-linux-keys build-mirror

# Явно UEFI-only, если пакет Limine собран по текущему UEFI-only рецепту.
sudo ./mklive.sh -u -k /srv/ru-linux-keys build-uefi

# Совместимый профильный wrapper и entry point релиза (по умолчанию minimal).
sudo ./mklive-image.sh -b minimal -- -k /srv/ru-linux-keys build-wrapper
sudo ./make-release.sh -k /srv/ru-linux-keys build-release
```

Рабочий каталог и ISO должны быть **новыми**. При ошибке рабочий каталог
сохраняется для диагностики, но частичный ISO не публикуется. Не удаляйте
каталог вручную, если ОС сообщает, что внутри остались mount points.

`-r` повторяемый; если указан хотя бы один, зеркало по умолчанию **не добавляется**.
Поддерживаются каталог с `Packages.adb`, каталог с `x86_64/Packages.adb`, путь
к самому индексу, `file:///...`, HTTPS URL компонента и HTTPS URL `.adb`.
Плоский индекс получает запись `ndx /absolute/path/Packages.adb`; `apk` не
добавляет лишний `/x86_64`. HTTPS-компонент получает `v3 URL`, а `apk` читает
`URL/x86_64/Packages.adb`. Пути/URL с пробелами, переводами строк и apk-макросами
не принимаются. Локальные компоненты можно передать отдельными `-r`.

По умолчанию используется контракт `settings`:

```text
set -default ru_linux_mirror=https://repo.ru-linux.ru
set -default ru_linux_branch=x86-64-v3
v3 ${ru_linux_mirror}/${ru_linux_branch} base core desktop
```

Строительные источники записываются отдельно в `BUILD_DIR/repositories` и
передаются через `--repositories-file`: мета-пакет не может подменить их
посреди установки. В итоговом rootfs остаётся официальная конфигурация зеркала,
а не путь `/srv/...` сборочной машины. Подписи проверяются по умолчанию;
`-U` — **явное небезопасное разрешение unsigned dev-пакетов**, не для релиза.
Ключевой каталог всё равно требуется.

Дополнительные параметры: `-A /path/apk`, `-K VERSION` при нескольких ядрах,
`-p 'package1 package2'`, `-c 'console=ttyS0,115200'`. Произвольные флаги apk,
загрузчик или алгоритм сжатия через эти параметры подменить нельзя.

```sh
# Только подготовка Live rootfs; архив опционален, только tar.zst.
sudo ./mkrootfs.sh -k /srv/ru-linux-keys -r /srv/packages \
    -o ru-linux-rootfs.tar.zst build-rootfs
```

Архив rootfs использует переносимый `tar -cpf` (без расширенных GNU-флагов);
это не формат бэкапа xattr/capabilities. Для ISO метаданные переносит mksquashfs.

## Профили и загрузка

* `profiles/minimal.packages`: ядро, dinit/dinit-chimera, chimerautils, dash,
  apk-tools, util-linux, shadow, kmod, udev, dhcpcd, iwd,
  ru-linux-base-settings, initramfs-tools и zstd. В rootfs остаются runtime
  утилиты. Включены DHCP, iwd, `zram-setup` и локальная консоль tty1.
* `profiles/installer.packages`: расширение minimal для Этапа 6 —
  cachyos-calamares, Cage, Mesa, turnstile, seatd. dinit запускает
  `/usr/libexec/ru-linux-installer` → `cage -- calamares` на консоли, без
  display manager/desktop. Пакетный контракт: службы `turnstiled`, `seatd`,
  executable `calamares`; работоспособность libseat/VT/DRM/Qt проверяется
  отдельно на Этапе 6. Это **каркас**, не обещание текущей готовности GUI.

В Live-rootfs создаётся собственная bootstrap-база root (сначала locked),
затем задаётся публичный пароль **root / ru-linux**. Не включайте SSH на таком
образе без отдельной политики доступа. Пользователи установленной ОС создаются
установщиком; passwd/shadow хоста не копируются.

Раскладка ISO:

```text
EFI/BOOT/BOOTX64.EFI
boot/limine/limine.conf
boot/limine/limine-uefi-cd.bin
boot/limine/limine-bios-cd.bin   # только hybrid
boot/limine/limine-bios.sys      # только hybrid
boot/vmlinuz-ru-linux
boot/initramfs
live/filesystem.squashfs
```

Меню использует `timeout: 2`, `protocol: linux`,
`kernel_path: boot():/boot/vmlinuz-ru-linux`,
`module_path: boot():/boot/initramfs` и
`cmdline: boot=live live-label=RU_LINUX_LIVE quiet loglevel=3 nowatchdog`.
Это отдельное **Live-меню**, не установленное Native/Fallback-меню settings.
При initramfs boot локальный ISO9660 носитель находится по метке
`RU_LINUX_LIVE`, SquashFS монтируется read-only, поверх создаётся tmpfs/OverlayFS.
Backing mounts находятся в `/run/live`, который initramfs-tools переносит в
новый корень. USB-носитель должен оставаться подключённым. Persistence/netboot нет.

### Защита initramfs от mimalloc

1. `ru-linux-base-settings` установлен, `/etc/ld.so.preload` и
   `/usr/lib/libmimalloc.so` остаются в настоящем rootfs.
2. На время `mkinitramfs` preload перемещается **за пределы rootfs**;
   trap восстанавливает его и при ошибке. Одного `unset LD_PRELOAD` недостаточно.
3. Собственный newc-разделитель распаковывает early/main архивы без GNU-only
   `unmkinitramfs`, удаляет `ld.so.preload` и `libmimalloc.so*`, включая ссылки.
4. Ранний x86 microcode остаётся **несжатым** перед zstd main-архивом — это
   требование Linux early microcode, а не альтернативный алгоритм сжатия.
   Main сжимается `zstd -T0 -3`. SquashFS: `-comp zstd -Xcompression-level 3`.
5. **Конечный** initramfs повторно распаковывается и проверяется. Ошибка,
   отсутствие `/init` или найденный allocator/preload запрещают создание ISO.

Обе boot.d-активации `zram-device@zram0` (admin/vendor) удаляются; используется
только `zram-setup` из settings. Глобальный preload не отключается в SquashFS.

## Проверки без root

```sh
# Нужны только доверенные Limine assets: ISO не создаётся, apk/mount не запускаются.
./mklive.sh -n -L /usr/share/limine -l /usr/bin/limine build-plan
python3 tools/check_limine.py build-plan/image minimal

# Только план пакетов/репозиториев: не нужны даже Limine assets.
./mkrootfs.sh -n -r /srv/packages build-rootfs-plan

# Базовые тесты: dash, shellcheck, Python >= 3.9.
./tests/run.sh

# Полный sandbox suite: реальные архивы/ISO, реальный парсер Limine и signed APKv3.
# Дополнительно: cc, openssl, apk-tools 3.x с mkpkg/mkndx, cpio, zstd,
# mksquashfs, unsquashfs, xorriso. Все три переменные нужны, чтобы не было skip.
LIMINE_SOURCE=/src/ru-linux/Limine \
REAL_APK=/usr/bin/apk RUN_IMAGE_TESTS=1 ./tests/run.sh
```

`-n` создаёт `DRY-RUN.txt` и **текстовые placeholders**, не загрузочный образ.
Полный suite использует настоящие BSD cpio/zstd/mksquashfs/xorriso и подписанный
тестовый APKv3-пакет. Только в тестах операции apk/chroot/mount и BIOS installer
для синтетического ISO заменены test doubles, а payload ядра/загрузчика — fixture.
Проверяется ISO9660/El Torito (BIOS 0x00 + UEFI 0xEF), извлечённое меню,
отсутствие mimalloc в initramfs, сохранность preload в rootfs и отказные сценарии.
Это **не** тест загрузки kernel/dinit/сети в QEMU.

Все 12 shell-файлов имеют `#!/bin/sh`; проверяются `dash -n` и
`shellcheck -s sh`, включая hooks и launcher без расширения `.sh`.
Используется переносимое подмножество флагов: `cp -R`, `rm -f`, `grep -E/-q`,
`find -name/-o/-exec/-print`, `tar -cpf/-C`; GNU-only флагов файловых утилит нет.
`tools/check_shell.py` проверяет синтаксис и политику флагов, но не подменяет
полный прогон всех утилит на собранной ru-linux.
