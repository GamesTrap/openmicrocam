# Installing OpenMicroCam on the YIZHAN 4K microscope camera

For the YIZHAN 4K HDMI/USB microscope camera (SigmaStar SSC8836 / Mercury6, GC8613); the tested board and firmware are in
[HARDWARE.md](HARDWARE.md).

You need Linux (Debian/Ubuntu); Windows and macOS are not tried. The camera is connected to the computer over USB. Run
every command from the repository's root; the dump and the microSD card's files are kept in `work/`, the build's in
`target/` and `stage/`.

## Save the original firmware

The dump of the camera's flash is what the build takes from the camera and the way back to the original firmware.

Install what unpacks the dump:

```sh
sudo apt install squashfs-tools pipx && pipx install jefferson
```

Take the microSD card out of the camera, if one is in it, and power the camera on again: with a card in, the computer
sees the camera only as a USB drive, without the network the installer works over.

Take the dump: the installer reads the flash over the camera's USB network and checks that it carries the firmware
OpenMicroCam is tested with.

```sh
tools/install/install.py dump
```

After a successful run the dump is `work/dump/nor.bin`: the camera's flash, the copy of the original firmware. The
rest of `work/dump` is the same flash unpacked, which the build reads.

## Build OpenMicroCam

The build sets up the tools and a kernel tree like the camera's, then builds microcamd, the kernel modules and the
USB gadget against the dump's libraries.

```sh
tools/install-toolchain.sh                             # Rust, zig, the arm cross compiler
sudo apt install make gcc flex bison bc
export PATH=$HOME/.cargo/bin:$HOME/.local/bin:$PATH
tools/mk-linklibs.sh                                   # the dump's libraries for linking
tools/install/prepare-ktree.sh                         # Linux 4.9.227 set up like the camera's kernel
cargo zigbuild --release --target armv7-unknown-linux-gnueabihf.2.30                                           # microcamd
for m in microcam-sys microcam-canvas microcam-rgn gc8613 udc-msb250x; do sh kmods/build-ko.sh kmods/$m; done  # kernel modules
kmods/g_webcam/build.sh                                # the USB gadget
camera/tools/build.sh camera/tools/fbhide.c            # fbhide: a small tool that hides the stock boot loader's logo
```

After a successful build `microcamd` and `microcam-menu` are in `target/armv7-unknown-linux-gnueabihf/release/`, the six
kernel modules (`.ko`) and `fbhide` in `stage/`.

## Install or update OpenMicroCam

The installer uploads the build to the camera, installs it and reboots the camera. An update is the same command after
a new build.

```sh
tools/install/install.py install
```

## Restore the original firmware

The installer puts the original files and settings from the dump back on the camera; with `-n` it only shows what it
would change.

```sh
tools/install/install.py uninstall
```

## Other ways

### With a microSD card

You can save the camera's firmware and install new firmware using a microSD card. The card must be formatted as FAT32.

**Save the camera's firmware**

1. Run this command. It creates the `work/card/dump` folder with three files.

   ```sh
   tools/install/install.py dump --card
   ```
2. Copy these three files to the root of the card. If the card already has files with these names, replace them.
3. Insert the card into the camera, power it on and wait for it to boot. The camera writes its firmware to `FLASH.BIN`
   on the card.
4. Copy `FLASH.BIN` from the card back to `work/card/dump`.
5. Run the same command again. It checks the firmware and saves it as `work/dump/nor.bin`.

   ```sh
   tools/install/install.py dump --card
   ```

**Save the firmware of a camera with a NAND flash (XHU4003)**

The steps above read a NOR flash. A camera with a SPI NAND flash ([HARDWARE.md](HARDWARE.md)) is read in eight files
instead; the result is the raw `work/dump/nand.bin`, and nothing else in this guide runs on that camera. Tried on one
XHU4003 only.

1. Run this command. It creates the `work/card/dump-nand` folder.

   ```sh
   tools/install/install.py dump --card --nand
   ```
2. Copy all its files to the root of the card.
3. Insert the card into the camera and power it on. The camera shows an upgrade screen with a progress bar and restarts.
   Power it off and take the card out: while the card is in, the camera restarts at every boot.
4. Copy `N00.BIN` to `N07.BIN` from the card back to `work/card/dump-nand`.
5. Run the same command again. It joins the files and saves them as `work/dump/nand.bin`.

   ```sh
   tools/install/install.py dump --card --nand
   ```

**Give the XHU4003 a USB network**

The XHU4003's stock firmware has no USB network: its USB gadget has no RNDIS function, so the camera is a webcam and
nothing more. This card puts our gadget in place of it, with telnet; the camera's own application keeps running. Nothing
of the camera's boot chain is written. Tried on one XHU4003: the card installed, and the camera then showed a USB network
and answered telnet with the stock login. The video of the vendor app through our gadget has not been checked.

1. Unpack the saved firmware. It needs `lzop`, `cpio` and `ubi_reader`.

   ```sh
   sudo apt install lzop cpio
   pipx install ubi_reader
   tools/install/unpack-dump.py work/dump/nand.bin
   ```
2. Build the gadget with the camera's own descriptors. The toolchain and the kernel tree are those of
   [Build OpenMicroCam](#build-openmicrocam).

   ```sh
   kmods/g_webcam/build.sh --stock
   ```
3. Build the card's files. The command stops when a file of the dump is not the one the card was made for.

   ```sh
   tools/install/xhu4003.py
   ```
4. Copy everything from `work/card/xhu4003` to the root of a FAT32 card. Insert the card into the camera and power it
   on. The camera restarts twice. Take the card out when the camera shows its picture: `MICROCAM/install.log` on the
   card ends with `OK`.
5. Connect the camera to the computer and give the computer's side of the network its address. The camera's USB driver
   drops frames larger than one USB packet, so the MTU is 400 on both ends.

   ```sh
   ip addr add 192.168.1.2/24 dev <the new enx… interface>
   ip link set <the same interface> mtu 400 up
   telnet 192.168.1.100
   ```

**Run microcamd on the XHU4003**

The card of the previous section also installs `microcamd` in place of the vendor app, with our IMX415 driver and our
gadget at the frame rates of the camera's two stock modes (4K at 30, 1080p at 60). Build these first, with the toolchain
and the kernel tree of [Build OpenMicroCam](#build-openmicrocam), then build the card again and run it as before.

```sh
tools/mk-linklibs.sh                                   # takes the libraries from the NAND dump; checks their SDK revision
cargo zigbuild --release --target armv7-unknown-linux-gnueabihf.2.30
for m in microcam-sys microcam-canvas imx415; do sh kmods/build-ko.sh kmods/$m; done
kmods/g_webcam/build.sh --xhu4003
tools/install/xhu4003.py
```

Tried on one XHU4003: it starts, shows the picture on HDMI and delivers 4K and 1080p over USB with the network up, and the USB disk of the card is not offered (the controller has no endpoint left for it next to the network and the video). The camera's five buttons work: they are read from the SoC's ADC (`/sys/devices/virtual/mstar/sar/value`), mapped to up, down, right (ok), menu and AE, and on/off is Left; the OSD menu program runs beside `microcamd`. The camera starts the vendor app instead, and the network stays, when `microcamd` fails three
times in a row; a file `MICROCAM-STOCK` on a card does that for one boot.

A card in the camera at boot puts its USB port in disk mode (the camera then shows the card as a USB disk, with no network),
so test the network without a card. The camera checks its network 100 s after it starts and, when it is missing, writes what
it saw to `MICROCAM/diag.txt` on a card that is in; three boots in a row without it set the camera back to its stock
behaviour. A file `MICROCAM-STOCK` in the root of a card does the same for one boot.

**Install OpenMicroCam**

1. Run this command. It creates the `work/card/install` folder with the files for the card.

   ```sh
   tools/install/install.py install --card
   ```
2. Copy everything from this folder to the root of the card: two files and the `OPENMICROCAM` folder. If the card
   already has files with these names, replace them.
3. Insert the card into the camera and power it on. The camera installs OpenMicroCam and reboots.

If OpenMicroCam does not start, the reason is in `OPENMICROCAM/install.log` on the card.

**Restore the original firmware**

1. Run this command. It creates the `work/card/stock` folder with the files for the card from the saved firmware
   (`work/dump`).

   ```sh
   tools/install/install.py uninstall --card
   ```
2. Copy everything from this folder to the root of the card: two files and the `OPENMICROCAM` folder. If the card
   already has files with these names, replace them.
3. Insert the card into the camera and power it on. The camera restores the original firmware and reboots.

### Over the serial console (UART)

You can save the camera's firmware and write it back over the serial console. The console carries only the commands for
the camera's boot loader: sending the firmware itself over it would take too long, so a microSD card carries it. How to
connect to the console: [SHELL-ACCESS.md](SHELL-ACCESS.md).

You need a card of 1 GB or more. The firmware is written straight to the card, bypassing the file system: no files
appear on the card, and any data stored in that place is destroyed. Use a card with no data you need, and format it
afterwards.

First start the console bridge in a separate terminal and leave it running.

```sh
python3 tools/cam/uart.py bridge
```

**Save the camera's firmware**

1. Insert the card into the camera and run this command.

   ```sh
   tools/install/install.py dump --serial
   ```
2. If the command asks, power the camera off and on. The camera writes its firmware to the card; this takes about
   20 seconds.
3. Power the camera off, move the card to a card reader and run the command again with the card's device (for example
   `/dev/sdb`). It reads the firmware from the card, checks it and saves it as `work/dump/nor.bin`.

   ```sh
   tools/install/install.py dump --serial --reader /dev/sdX
   ```

**Write the firmware back**

1. Insert the card into a card reader and run this command. It writes the saved firmware to the card.

   ```sh
   tools/install/restore-region.sh /dev/sdX
   ```
2. Move the card to the camera and run this command. It writes the firmware to the camera.

   ```sh
   tools/install/restore-region.sh
   ```
3. If the command asks, power the camera off and on. Do not touch the power while the write is in progress.

To write only one part of the firmware instead of all of it, add its name in the second step, for example
`tools/install/restore-region.sh customer`. The parts: `KERNEL`, `rootfs`, `miservice`, `customer`, `MISC`.
