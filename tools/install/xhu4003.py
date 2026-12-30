#!/usr/bin/env python3
"""The install card for the Yizhan XHU4003 (SPI NAND, no USB network on its stock firmware): our USB gadget with the RNDIS
function, telnet, and the vendor's app running as before. The camera is not opened and nothing of its boot chain is written.

usage: xhu4003.py [OUTDIR]     OUTDIR defaults to work/card/xhu4003; it is emptied, then filled with the card's files
With microcamd built (docs/INSTALL.md) the card installs it and turns it on; without, the vendor's app keeps running.
Reads the camera's unpacked dump (MICROCAM_SYSROOT, from `unpack-dump.py nand.bin`) and the gadget built with
`kmods/g_webcam/build.sh --stock` (MICROCAM_STAGE/g_webcam-stock.ko). Copy OUTDIR's files into the root of a FAT32 card.

How the card runs:
 1. Normal boot with the card in: the stock sd_version_recognition finds H161X.bin and an sd_version.txt whose version
    differs from the camera's, sets ota_upgrade_status 2 and reboots.
 2. U-Boot runs on that boot and runs the card's H161X.bin: it makes the card inert (sd_version.txt gets the camera's own
    version), sets ota_upgrade_status back to 0, and boots Linux once with BOOTARGS.TXT: the stock command line plus a
    shell as the first process, which mounts /config and the card and runs MICROCAM/install.sh.
 3. install.sh checks the camera's files, installs our gadget and a patched copy of the vendor app's USB plugin into
    /customer/microcam, adds one line to /customer/set.sh, logs to MICROCAM/install.log and reboots.
Written after tools/imx678/mkcard.py of the IMX678 fork (github.com/Scalee/openmicrocam), for this camera's own files.
"""
import hashlib, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from install import CARD_ADDR, CARD_DONE, CARD_SIZE, CARD_TRIGGER, CARD_VERSION, card_script  # noqa: E402
import hostconf  # noqa: E402  (install.py has put tools/ on the path)

REPO = os.path.dirname(os.path.dirname(HERE))
CAM = os.path.join(REPO, 'camera', 'xhu4003')
CARD_DIR = 'MICROCAM'
VER_SIZE = 0x200                           # sd_version.txt and VEROK.TXT: one size, U-Boot writes over it in place
# the files of the firmware the patch and the hook were made for (md5, as the camera's busybox has it)
BUILT_MCD = {'microcamd': ('target', 'armv7-unknown-linux-gnueabihf', 'release', 'microcamd'),
             'microcam-menu': ('target', 'armv7-unknown-linux-gnueabihf', 'release', 'microcam-menu'),
             'microcam_sys.ko': ('stage',), 'microcam_canvas.ko': ('stage',), 'drv_ms_cus_imx415_MIPI.ko': ('stage',),
             'g_webcam.ko': ('stage', 'g_webcam-xhu4003.ko')}
MCD = ['start.sh', 'config.toml', 'policy.toml']
MADE_FOR = {'customer/version.txt': None, 'customer/set.sh': 'd5edba794177cc343683fd4bd8c234de',
            'customer/lib/plugins/libmain_uvc.so': '8ec5569909e65decec54a86005d44eb0',
            'miservice/modules/4.9.227/g_webcam.ko': '773bc195d5cfe8741e61b9f56529446b'}

# the first process of the one-time boot: what rcS and /etc/init.sh do up to the card (the GPIOs init.sh switches on and
# the UBI volumes), then MICROCAM/install.sh; any failure falls through to a reboot, and the next boot is the normal one
RDINIT = ('mount -t proc p /proc;mount -t sysfs s /sys;mount -t devtmpfs d /dev||mdev -s;'
          'cd /sys/class/gpio;for g in 130 136 138;do echo $g>export;echo out>gpio$g/direction;echo 1>gpio$g/value;done;'
          'insmod /lib/modules/4.9.227/ubi.ko;insmod /lib/modules/4.9.227/ubifs.ko;mdev -s;'
          'ubiattach /dev/ubi_ctrl -m 10;mdev -s;mount -t ubifs ubi0:miservice /config;cd /config/modules/4.9.227;'
          f'for m in mmc_core pwrseq_simple mmc_block kdrv_sdmmc fat vfat;do insmod $m.ko;done;sleep 3;mdev -s;'
          f'mount -t vfat /dev/mmcblk0p1 /mnt&&exec sh /mnt/{CARD_DIR}/install.sh;sleep 5;reboot -f')


def md5(path):
    return hashlib.md5(open(path, 'rb').read()).hexdigest()


def version_file(v):
    text = f'version:{v}\n'.encode()
    return text + b'#' * (VER_SIZE - len(text) - 1) + b'\n'


def main():
    if len(sys.argv) > 2 or sys.argv[1:] in (['-h'], ['--help']):
        sys.exit(__doc__.strip())
    conf = hostconf.get
    sysroot, stage = conf('MICROCAM_SYSROOT'), conf('MICROCAM_STAGE')
    out = sys.argv[1] if len(sys.argv) == 2 else os.path.join(REPO, 'work', 'card', 'xhu4003')
    for rel, want in MADE_FOR.items():
        p = os.path.join(sysroot, rel)
        if not os.path.isfile(p):
            sys.exit(f'xhu4003: {p} is missing: unpack the dump first (unpack-dump.py nand.bin)')
        if want and md5(p) != want:
            sys.exit(f'xhu4003: {rel} of this dump is not the file the card was made for; nothing was built')
    gadget = os.path.join(stage, 'g_webcam-stock.ko')
    if not os.path.isfile(gadget):
        sys.exit(f'xhu4003: {gadget} is missing: build it (kmods/g_webcam/build.sh --stock)')
    built = {}
    for name, where in BUILT_MCD.items():
        built[name] = os.path.join(stage, where[1] if len(where) > 1 else name) if where[0] == 'stage' else os.path.join(REPO, *where)
    have = [n for n, p in built.items() if os.path.isfile(p)]
    if have and len(have) < len(built):
        sys.exit(f'xhu4003: microcamd is only partly built; missing: {", ".join(n for n in built if n not in have)} '
                 f'(docs/INSTALL.md «Build OpenMicroCam»)')
    camera_version = open(os.path.join(sysroot, 'customer/version.txt')).read().strip().split(':', 1)[-1]
    env = dict(l.split('=', 1) for l in open(os.path.join(sysroot, 'env.txt')).read().splitlines() if '=' in l)
    boot = [c.strip() for c in env['bootcmd'].split(';')]
    if boot[:3] != ['nand read.e 0x22000000 KERNEL 0x460000', 'nand read.e 0x21000000 rootfs 0x4c0000', 'bootm 0x22000000']:
        sys.exit(f'xhu4003: the dump\'s boot command is not the one the card was made for: {env["bootcmd"]}')
    bootargs = f'bootargs={env["bootargs"]} rdinit=/bin/sh -- -c "{RDINIT}"\n'.encode()
    if len(bootargs) - len('bootargs=') - 1 >= 1024:
        sys.exit('xhu4003: the kernel command line is longer than the 1023 bytes ARM takes')

    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, CARD_DIR, 'patches'))
    if have:
        os.makedirs(os.path.join(out, CARD_DIR, 'mcd'))

    def put(rel, data):
        with open(os.path.join(out, rel), 'wb') as f:
            f.write(data)

    script = [
        # the card inert first, so that a failure further on cannot leave a card that reboots the camera at every boot
        f'fatload mmc 0 {CARD_ADDR} VEROK.TXT',
        f'fatwrite mmc 0 {CARD_ADDR} sd_version.txt {VER_SIZE:#x}',
        f'fatload mmc 0 {CARD_ADDR} {CARD_DONE}',
        f'fatwrite mmc 0 {CARD_ADDR} {CARD_TRIGGER} {CARD_SIZE:#x}',
        'setenv ota_upgrade_status 0',
        'saveenv',
        # Linux once, with the one-time command line (in RAM only: nothing saves the environment after this)
        'fatload mmc 0 0x22000000 BOOTARGS.TXT',
        f'env import -t 0x22000000 {len(bootargs):#x}',
    ] + boot[:3]
    put('BOOTARGS.TXT', bootargs)
    put(CARD_TRIGGER, card_script(script))
    put(CARD_DONE, card_script([]))
    put('sd_version.txt', CARD_VERSION)      # the dump card's: its version differs from the camera's, which the camera took
    put('VEROK.TXT', version_file(camera_version))
    text = lambda name: open(os.path.join(CAM, name), 'rb').read().replace(b'\r\n', b'\n')
    for name in ('install.sh', 'hook.sh'):
        put(f'{CARD_DIR}/{name}', text(name))
    conf = text('hook.conf')
    if have:                                    # the card's intent: microcamd on when it carries it
        assert conf.count(b'\nMICROCAM_RUN=0\n') == 1
        conf = conf.replace(b'\nMICROCAM_RUN=0\n', b'\nMICROCAM_RUN=1\n')
    put(f'{CARD_DIR}/hook.conf', conf)
    put(f'{CARD_DIR}/patches/libmain_uvc.so.patch', text('patches/libmain_uvc.so.patch'))
    data = open(gadget, 'rb').read()
    put(f'{CARD_DIR}/g_webcam.ko', data)
    put(f'{CARD_DIR}/md5.txt', f'{hashlib.md5(data).hexdigest()}  g_webcam.ko\n'.encode())
    if have:
        sums = []
        for name in MCD + list(built):
            blob = text(name) if name in MCD else open(built[name], 'rb').read()
            put(f'{CARD_DIR}/mcd/{name}', blob)
            sums.append(f'{hashlib.md5(blob).hexdigest()}  {name}\n')
        put(f'{CARD_DIR}/mcd/md5.txt', ''.join(sums).encode())
    print(f'{os.path.relpath(out)}: {CARD_TRIGGER} ({len(script)} lines), {CARD_DONE}, sd_version.txt, VEROK.TXT, BOOTARGS.TXT, '
          f'{CARD_DIR}/.\nCopy them into the root of an empty FAT32 microSD card, put it in the camera and switch the camera '
          f'on: it restarts twice (about a minute). Take the card out when the camera shows its picture; {CARD_DIR}/install.log '
          f'on the card ends with OK.')


if __name__ == '__main__':
    main()
