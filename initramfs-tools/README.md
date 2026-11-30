# ru-linux local Live backend

`hooks/live` installs the storage/USB and SquashFS/OverlayFS modules and tools.
`scripts/live` implements the initramfs-tools `boot=live` mountroot contract:
ISO9660 medium by label → read-only SquashFS → writable tmpfs/OverlayFS.
Backing mounts stay in `/run/live`, moved by initramfs-tools into the real root.

No netboot, network filesystems, persistence, old kernels or desktop-specific
boot code is included. Initramfs generation and its final archive audit are in
`../lib/initramfs.sh`. The previous Debian live-boot license is retained.
