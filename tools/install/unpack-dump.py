#!/usr/bin/env python3
"""Unpack a dump of the camera into the tree the build and checkparts.py read.

usage: unpack-dump.py NOR.BIN|NAND.BIN [OUTDIR]
NOR.BIN: the whole 16 MB flash, or the flash up to the end of its last partition (a dump read through the camera's
kernel, `install.py dump`). OUTDIR gets: nor.bin (a copy), kernel-Image (the kernel uncompressed from its uImage), rootfs/ and miservice/ (squashfs),
customer/ (jffs2), env.txt (U-Boot's environment, one NAME=value a line). OUTDIR defaults to MICROCAM_SYSROOT
(docs/TOOLS.md), where the build and the install look for the dump.
Needs unsquashfs (squashfs-tools) and jefferson (pip install jefferson). The regions are those of the tested camera's
partition table; checkparts.py stops when the table (MXPT) of a dump differs.
NAND.BIN: the 128 MiB flash of a camera with a SPI NAND (`install.py dump --card --nand`; the XHU4003). OUTDIR gets nand.bin
(a copy), env.txt, rootfs/ (the initrd), and miservice/ and customer/ (UBIFS volumes). Needs lzop, cpio and ubi_reader
(pipx install ubi_reader). The regions are those of the XHU4003's partition table.
"""
import binascii, lzma, os, shutil, struct, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from checkparts import MTD, hostconf  # noqa: E402

NAND = 128 << 20
NAND_MAGIC = b'MSTARSEMIUSFDCIS'
NAND_REGIONS = {'ENV0': (0x400000, 0x20000), 'rootfs': (0xe40000, 0x560000), 'ubi0': (0x14e0000, NAND - 0x14e0000)}
FLASH = 16 << 20
PARTITIONED = MTD[-1][1] + MTD[-1][2]  # the end of the last partition
REGIONS = {'UBOOT_ENV': (0x6F000, 0x1000), 'KERNEL': (0x70000, 0x210000), 'rootfs': (0x280000, 0x200000),
           'miservice': (0x480000, 0x400000), 'customer': (0x880000, 0x610000)}


def env(blob):
    """U-Boot's environment block: CRC32 (little endian) of the rest, then NAME=value strings up to an empty one."""
    crc = struct.unpack('<I', blob[:4])[0]
    if binascii.crc32(blob[4:]) != crc:
        raise SystemExit('unpack: the U-Boot environment fails its CRC')
    return [s.decode('latin-1') for s in blob[4:].split(b'\0\0')[0].split(b'\0') if s]


def unpack_nand(nand, out):
    for tool, pkg in (('lzop', 'sudo apt install lzop'), ('cpio', 'sudo apt install cpio'),
                      ('ubireader_extract_files', 'pipx install ubi_reader')):
        if not shutil.which(tool):
            sys.exit(f'unpack: {tool} is not installed ({pkg})')
    os.makedirs(out, exist_ok=True)
    off, size = NAND_REGIONS['ENV0']
    open(os.path.join(out, 'env.txt'), 'w').write(''.join(l + '\n' for l in env(nand[off:off + size])))
    with tempfile.TemporaryDirectory() as tmp:
        off, size = NAND_REGIONS['rootfs']
        # the initrd: lzop, then a newc cpio archive; the region is longer than the stream, which lzop reports after the data
        cpio = subprocess.run(['lzop', '-dc', '-'], input=nand[off:off + size], capture_output=True).stdout
        if cpio[:6] != b'070701':
            sys.exit('unpack: the rootfs region is not an lzop-compressed cpio archive')
        dest = os.path.join(out, 'rootfs')
        shutil.rmtree(dest, ignore_errors=True)
        os.makedirs(dest)
        p = subprocess.run(['cpio', '-idm', '--quiet', '--no-absolute-filenames'], input=cpio, cwd=dest, capture_output=True)
        # a device node cannot be made without root: the files are what is read
        print(f'rootfs: {sum(len(f) for _, _, f in os.walk(dest))} files')
        off, size = NAND_REGIONS['ubi0']
        img = os.path.join(tmp, 'ubi0.img')
        open(img, 'wb').write(nand[off:off + size])
        p = subprocess.run(['ubireader_extract_files', '-k', '-o', os.path.join(tmp, 'ubi'), img], capture_output=True, text=True)
        vol = [d for d, _, _ in os.walk(os.path.join(tmp, 'ubi')) if os.path.basename(d) in ('miservice', 'customer')]
        if p.returncode != 0 or len(vol) != 2:
            sys.exit(f'unpack: ubi0 failed: {(p.stderr or p.stdout).strip()[-300:]}')
        for d in vol:
            name = os.path.basename(d)
            shutil.rmtree(os.path.join(out, name), ignore_errors=True)
            shutil.copytree(d, os.path.join(out, name), symlinks=True)
            print(f'{name}: {sum(len(f) for _, _, f in os.walk(os.path.join(out, name)))} files')


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__.strip().split('\n')[2])
    src = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) == 3 else hostconf.get('MICROCAM_SYSROOT')
    nor = open(src, 'rb').read()
    if nor[:16] == NAND_MAGIC and len(nor) == NAND:
        if os.path.abspath(src) != os.path.abspath(os.path.join(out, 'nand.bin')):
            os.makedirs(out, exist_ok=True)
            shutil.copyfile(src, os.path.join(out, 'nand.bin'))
        unpack_nand(nor, out)
        print(f'the dump is {os.path.join(out, "nand.bin")}: the camera\'s flash, the copy of the original firmware. The rest of '
              f'{out} is the same flash unpacked, which the build reads')
        return
    if len(nor) not in (FLASH, PARTITIONED):
        sys.exit(f'unpack: {src} has {len(nor)} bytes, a dump of this flash has {FLASH} (or {PARTITIONED}, read through '
                 f'the kernel)')
    # pipx puts jefferson into ~/.local/bin, which a shell opened before that install does not search
    os.environ['PATH'] += os.pathsep + os.path.expanduser('~/.local/bin')
    for tool, pkg in (('unsquashfs', 'sudo apt install squashfs-tools'), ('jefferson', 'pipx install jefferson')):
        if not shutil.which(tool):
            sys.exit(f'unpack: {tool} is not installed ({pkg})')
    os.makedirs(out, exist_ok=True)
    if os.path.abspath(src) != os.path.abspath(os.path.join(out, 'nor.bin')):
        shutil.copyfile(src, os.path.join(out, 'nor.bin'))
    off, _ = REGIONS['KERNEL']
    size = struct.unpack('>I', nor[off + 12:off + 16])[0]
    open(os.path.join(out, 'kernel-Image'), 'wb').write(lzma.decompress(nor[off + 64:off + 64 + size]))
    off, size = REGIONS['UBOOT_ENV']
    open(os.path.join(out, 'env.txt'), 'w').write(''.join(l + '\n' for l in env(nor[off:off + size])))
    with tempfile.TemporaryDirectory() as tmp:
        for name, tool in (('rootfs', 'squashfs'), ('miservice', 'squashfs'), ('customer', 'jffs2')):
            off, size = REGIONS[name]
            img = os.path.join(tmp, name)
            open(img, 'wb').write(nor[off:off + size])
            dest = os.path.join(out, name)
            if os.path.exists(dest):
                shutil.rmtree(dest)
            cmd = (['unsquashfs', '-no-xattrs', '-quiet', '-d', dest, img] if tool == 'squashfs'
                   else ['jefferson', '-d', dest, img])
            p = subprocess.run(cmd, capture_output=True, text=True)
            if p.returncode != 0 or not os.path.isdir(dest):
                sys.exit(f'unpack: {name} failed: {(p.stderr or p.stdout).strip()[-300:]}')
            n = sum(len(f) for _, _, f in os.walk(dest))
            print(f'{name}: {n} files')
    print(f'the dump is {os.path.join(out, "nor.bin")}: the camera\'s flash, the copy of the original firmware. The rest of '
          f'{out} is the same flash unpacked, which the build reads')


if __name__ == '__main__':
    main()
