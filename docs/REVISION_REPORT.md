# Ревизия ru-linux/chimera-live — 2026-11-30

Ветка: `arena/7989e799-chimera-live`, база: `ff9a5905c13c2dfa38518eb58b54b4e9c6e72629`.

**Итог:** адаптация генератора и sandbox-проверки выполнены. Полный загружаемый
MVP-дистрибутив не собран и в VM не проверен; критерий завершения Этапа 3 этим
отчётом **не объявляется выполненным**. Синтетические ISO в тестах не являются
готовыми образами ru-linux.

## 1. Что сделано

### Скрипты сборки и контракты

* `mkrootfs.sh` переписан для нативного x86_64 и APKv3. Поддерживает выбор
  профиля, повторяемый `-r`, явные ключи `-k`, явный unsigned-dev режим `-U`,
  план `-n` и необязательный `.tar.zst`. Отказ от delta-overlay tarballs,
  устаревших архитектур, чужих зеркал/ключей и GNU tar feature probing.
* `lib.sh`: `check_arch`, `check_profile`, `check_line`, `new_dir`,
  `load_packages`, `mount_root`, `unmount_root`, `cleanup` — валидация входов,
  безопасный printf, ограничение globbing только при проверке списка пакетов,
  учёт собственных mount points и обратный порядок размонтирования. Ошибочный
  или частичный ISO не публикуется; существующие output/build не перезаписываются.
* `lib/rootfs.sh`: `prepare_repositories`, `local_repository`, `run_apk`,
  `prepare_keys`, `build_rootfs`, `configure_live_root`, `enable_service`.
  Реально исследована плоская раскладка builder: `.apk` + `Packages.adb`.
  Для неё формируется `ndx /absolute/path/Packages.adb`, а не ошибочное повторное
  добавление `/x86_64`. Поддержаны и индексы в архитектурном подкаталоге.
  Сборочная конфигурация передаётся отдельным `--repositories-file` и не может
  быть затёрта установкой settings; в Live-rootfs возвращается официальное зеркало.
* `data/repositories` повторяет APKv3-контракт settings:
  `https://repo.ru-linux.ru/x86-64-v3/{base,core,desktop}` с добавляемым apk
  `/x86_64/Packages.adb`. `-r` полностью заменяет defaults, допускает смешанный
  явный набор local/HTTPS источников и не отключает проверку подписей автоматически.
* `build_rootfs` создаёт собственные root passwd/group/shadow, сначала с locked
  паролем, mode 0600 для shadow и 0700 для `/root`. Хостовые аккаунты не копируются.
  `data/issue.in` документирует публичные Live-учётные данные `root / ru-linux`.
* Runtime `chimerautils`, dash и apk-tools **не удаляются** после установки.
  `ru-linux-base-settings` обязателен. Его `/etc/ld.so.preload` и mimalloc
  сохраняются в SquashFS. `zram-device@zram0` удаляется из admin/vendor boot.d,
  включается только settings-служба `zram-setup`; также включены DHCP/iwd.

### Загрузчик и ранняя загрузка

* `mklive.sh` переписан: единственная архитектура x86_64, единственная ФС SquashFS,
  единственный загрузчик Limine. `lib/boot.sh` реализует `check_limine`,
  `prepare_boot`, `make_iso`: проверку assets, генерацию colon-syntax меню,
  ISO9660/El Torito BIOS+UEFI, EFI disk partition и вызов `limine bios-install`.
  Бинарники берутся из локальной установки ru-linux/Limine, не скачиваются из
  постороннего upstream в обход builder. Для UEFI-only нужен явный `-u`.
* Конфиг ISO: `boot/limine/limine.conf`, `timeout: 2`, `protocol: linux`,
  `kernel_path: boot():/boot/vmlinuz-ru-linux`,
  `module_path: boot():/boot/initramfs`, `boot=live live-label=RU_LINUX_LIVE`.
  Установленное Native/Fallback-меню settings не подменяется Live-меню.
* `lib/initramfs.sh`: `select_kernel` поддерживает kernel layout recipes,
  обнаруживает неоднозначность и позволяет выбрать `-K VERSION`, проверяет
  kernel config для initrd/zstd/SquashFS/OverlayFS/ISO9660/loop.
* `build_initramfs` переносит preload **за пределы target rootfs** на время
  mkinitramfs, восстанавливает trap-ом при успехе и ошибке. Это принципиально
  надёжнее, чем просто очистить `LD_PRELOAD`. Обычный rootfs сохраняет mimalloc.
* `unpack_initramfs`, `copy_cpio_range`, `pack_cpio`, `repack_initramfs`,
  `sanitize_initramfs`, `audit_initramfs_tree` реализуют собственное разделение
  newc early/main архивов и аудит. Удаляются файлы и symlink-и `ld.so.preload`,
  `libmimalloc.so*` во всех частях. Ранний микрокод сохраняется несжатым перед
  zstd main — по контракту ранней x86 microcode loading. Проверяется **повторно
  распакованный конечный файл**, а не только staging-каталог.
* `initramfs-tools/hooks/live`: только локальный storage/USB/ISO/SquashFS/OverlayFS
  набор. `scripts/live`: `mount_top`, `mount_premount`, `mountroot`, `mount_bottom`
  для локального носителя по метке → RO SquashFS → tmpfs/OverlayFS. Mount callbacks
  явно перекрывают NFS/local defaults initramfs-tools, backing mounts остаются в
  `/run/live` до switch-root. Нет netboot, persistence и desktop hooks.

### Профили, удаление устаревшего кода, тесты

* `profiles/minimal.packages` — консольный MVP; `data/live-console` — tty1/getty.
* `profiles/installer.packages`, `profiles/installer/{installer-kiosk,start-installer}`
  — каркас Этапа 6: dinit → Cage → Calamares, native Wayland, приватный runtime dir,
  зависимости от turnstile/seatd, без display manager/полного рабочего стола.
* `mklive-image.sh`, `make-release.sh` упрощены до POSIX wrappers общего генератора;
  удалены desktop/platform loops и устаревающие release stamps.
* Полностью удалены `grub/`, `yaboot/`, `sfdisk/`, `limine/limine.conf.in`,
  чужие `keys/`, `mkimage.sh`, `mkpart.sh`, `mkrootfs-platform.sh`, `unrootfs.sh`,
  `publish-docker.sh`, старые `initramfs-tools/bin/`, `lib/live/boot/`, `hooks/kms`.
  systemd-boot в исходном дереве отсутствовал; альтернативного пути для него нет.
* Добавлены `tests/run.sh`, `tests/test_live.py`, `tests/limine-parser.c`,
  `tools/check_shell.py`, `tools/check_limine.py`. Обновлены `README.md`,
  `initramfs-tools/README.md`, `.gitignore`; toolchain, test keys, ISO и Python
  cache не включены в Git.

### Атомарные Conventional Commits

| Коммит | Содержание |
| --- | --- |
| `27494f5` | удаление не-x86 платформенных утилит, legacy assets и чужих ключей |
| `7439809` | APKv3 rootfs и удаление старого live-boot |
| `c0df016` | Limine ISO, local Live backend и проверяемый zstd initramfs |
| `c833e20` | kiosk-каркас installer и профильные/release wrappers |
| `9929d8d` | собственная locked bootstrap-база аккаунтов Live-rootfs |
| `b6eaa95` | явные mount lifecycle callbacks initramfs-tools |
| `7479d72` | переносимое крупноблочное копирование архивов |
| `e15cb36` | POSIX/contract/signed APKv3/ISO sandbox tests |
| `8a2c3e3` | текстовая проверка бинарных сигнатур без NUL в shell-переменных |
| `7f65eaa` | публикация готового ISO с режимом 0644 и проверкой в тесте |

Тела коммитов содержат функции/файлы, обоснование переносимости, фактически
выполненные на тот момент проверки и ограничения. Изменения соседних репозиториев
и push/PR в рамках этой задачи не выполнялись.

## 2. Какие оптимизации применены

* Удалено более 6000 строк прежнего дерева, преимущественно платформенных и
  live-boot сценариев. Нет ARM/PowerPC/RISC-V dispatch, GRUB/yaboot, 32-bit EFI,
  GNOME/Plasma, сетевой загрузки и persistence. Отдельный хостовый Chimera rootfs
  для сборочных утилит больше не устанавливается.
* SquashFS: только `-comp zstd -Xcompression-level 3 -processors JOBS`, по
  умолчанию число online CPU. Основной initramfs: `zstd -T0 -3`; начальная
  генерация mkinitramfs также явно выбирает zstd level 3 и threaded defaults.
  Никаких gzip/xz/lzma ветвей сжатия в генераторе нет.
* Большой сжатый поток копируется переносимым `tail -c +N`; тело early-архива —
  `dd bs=4096`, byte I/O только на небольших границах. Сигнатуры/нулевое padding
  читаются текстовым `od`, не через undefined binary command substitutions.
* Исключены GNU-only tar probing, GNU dd byte flags и зависимость от
  `unmkinitramfs` с неподдерживаемыми BSD cpio опциями. Используются POSIX
  функции/getopts/арифметика/quoting, нет `local`, массивов или pipefail.
* Не заявляются замеренные ускорение загрузки или размер релизного ISO:
  реальные OS payload и VM-тест ещё отсутствуют. Повторная распаковка/audit
  имеет намеренную стоимость I/O ради гарантии чистого конечного initramfs.

## 3. Результаты проверки в песочнице

### Команды и результаты

```sh
PATH="$PWD/.cache/tools:$PWD/.cache/shellcheck/bin:$PATH" \
LIMINE_SOURCE="$PWD/.cache/context/Limine" \
REAL_APK="$PWD/.cache/tools/apk-build/src/apk" \
RUN_IMAGE_TESTS=1 dash tests/run.sh

git diff --check
```

**Успешно: 34/34 теста, без skips. Все 12 shell-исходников: `dash -n`,
`shellcheck -s sh` (ShellCheck 0.11.0), policy переносимых флагов — PASS.**

Для signed-APK теста в `.cache/` отдельно собран ru-linux/apk-tools:
`meson setup ... -Dhelp=disabled -Ddocs=disabled -Dlua=disabled
-Dpython=disabled -Dtests=disabled -Dzstd=enabled`, затем
`meson compile -C .cache/tools/apk-build -j4` — успешно.
Это сборка тестового инструмента, не всего дистрибутива.

Фактически использованные инструменты: apk-tools 3.0.8 из `84f46aec`,
Limine parser 12.11.3 из `7166c860`, BSD cpio/libarchive 3.9.0dev,
zstd CLI 1.6.0 из source checkout, squashfs-tools 4.7.4, xorriso 1.3.0.
Отсутствовавшие host tools собраны/развёрнуты в игнорируемой `.cache/`;
бинарники в patch не включены.

### Что доказано

* Настоящий парсер `common/lib/config.c` Limine с host harness прочитал
  сгенерированный конфиг и выдал ожидаемые global/entry options и пути.
* Настоящий apk создал zstd APKv3 пакет и подписанный `Packages.adb`, установил
  payload через `prepare_repositories`/`run_apk` из плоского репозитория в
  временный usermode-root, а без доверенного публичного ключа отказал.
* Настоящие BSD cpio/zstd упаковали/распаковали итоговый initramfs: preload,
  mimalloc regular files и symlink-и удалены, `/init` и многоблочный early
  microcode сохранены. Повреждённый/truncated архив не принимается.
* Настоящие mksquashfs/unsquashfs подтвердили `Compression zstd`; настоящий
  xorriso собрал и извлёк синтетический ISO. Прямой разбор ISO9660/El Torito
  проверил метку, validation checksum и BIOS 0x00 + UEFI 0xEF entries;
  UEFI-only вариант содержит только 0xEF. Извлечённый конфиг валиден.
* Проверены ошибки архитектуры, профиля, jobs, отсутствующих assets/индекса,
  whitespace/newline repository injection, package globbing и shell/config
  injection, существующих output/build, отказа initramfs и BIOS installer.
  При ошибке preload восстановлен, cleanup вызван, итоговый ISO не опубликован.
* Fixture-root сохраняет свои rootfs preload/mimalloc, защищённые
  account permissions, `zram-setup` и отсутствие конфликтной zram-активации;
  installer scaffold включает kiosk, а не полноценный desktop.

В ходе проверки исправлены глобальное отключение globbing (мешало ключам и
ядрам), несовместимость внешнего unmkinitramfs с BSD cpio, наследование NFS
mount callbacks, мелкоблочный I/O и binary/NUL command substitutions.

### Границы доказательства

**Не выполнялись:** полноценная установка набора ru-linux OS-пакетов,
реальный chroot/mount процесс сборки ОС, `limine bios-install` с настоящими
BIOS binaries, BIOS/UEFI boot в QEMU/OVMF, запуск kernel/dinit, проверка сети,
Wayland/seat/VT/Calamares. Все эти пункты остаются release gates.

В ISO-тестах `apk`, `chroot`, `mount`, `umount`, BIOS installer — явно
изолированные test doubles, ядро и загрузочные assets — незагрузочные fixtures.
Signed APKv3 test, парсер, компрессоры, SquashFS и xorriso при этом настоящие.
Полный userland chimerautils не собирался: применён поддерживаемый POSIX/FreeBSD
набор флагов, статическая policy и реальный BSD cpio, но не runtime-сертификация
всех утилит. Удалённое зеркало не проверялось: сетевой доступ песочницы не
разрешает домен repo.ru-linux.ru.

## 4. Влияние на другие репозитории ru-linux

Изучены четыре общих файла `recipes/AI/{01-project-overview,
02-ai-engineer-prompt,04-org-repositories,05-roadmap}.md` из ветки
`arena/573830ca-recipes` (HEAD `1c1a4872935ea1ff0e52eb859d83fc71f7cf5a25`),
контракты settings (`arena/fb09c651-settings`,
`8ed55695de19dec232901599b8f562e30d1101eb`), а также реальные рецепты Linux,
Limine/dinit-chimera, package/index publisher builder и парсер apk.

* **recipes / Limine:** текущий рецепт явно задаёт `--disable-bios`,
  `--disable-bios-cd`. Для запрошенного hybrid необходимо включить BIOS+BIOS-CD,
  выпустить `limine-bios.sys`, `limine-bios-cd.bin` и matching BIOS-capable tool.
  В коде Limine BIOS backend сохранён; это изменение packaging policy, не повод
  возвращать другой загрузчик. До согласования допустим только **явный `-u`**.
* **recipes:** нужен полный пакетный closure minimal. В изученном дереве ещё нет
  `ru-linux-base-settings`, util-linux/shadow/kmod/udev/dhcpcd/iwd,
  initramfs-tools/zstd и части зависимостей. Нужны dinit-сервисы сети, init,
  getty/chpasswd и перенесённые на BSD userland initramfs-tools. Имена/пути
  контрактов приведены в README, ошибки не маскируются фиктивными пакетами.
* **linux / recipes:** согласовать обязательные `BLK_DEV_INITRD`, `RD_ZSTD`,
  `SQUASHFS_ZSTD`, `BLK_DEV_LOOP`, `SQUASHFS`, `OVERLAY_FS`, `ISO9660_FS` и
  storage/USB drivers; установленный module-tree config проверяется генератором.
* **settings:** менять preload, zram или репозитории не требуется. Генератор
  сохраняет эти контракты и отдельно создаёт Live-меню. Установщик по-прежнему
  отвечает за ESP `/boot`, Native/Fallback menu и `default_entry: 2` до native kernel.
* **builder:** менять плоский publisher не нужно. Для релиза необходимо передавать
  подписи/публичные ключи и согласованные Limine host assets. Отсутствие доверенного
  ключа — ошибка, а не основание автоматически разрешать unsigned-пакеты.
* **cachyos-calamares / turnstile / recipes:** Этап 6 должен предоставить пакеты
  Cage/Mesa/seatd, службы `turnstiled`/`seatd`, executable `calamares`, проверить
  native Wayland/Qt, DRM/VT, ввод, права и жизненный цикл kiosk/перезагрузки.
  Загрузка полноценного Live desktop для этого не предусмотрена.

После закрытия пакетных контрактов следующий обязательный шаг — настоящий
minimal ISO с бинарниками ru-linux и отдельные BIOS + UEFI/OVMF VM boot tests,
затем проверка dinit, shell, глобального mimalloc, сети и установки пакетов.
