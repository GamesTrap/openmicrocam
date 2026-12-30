# Supported hardware — the YIZHAN 4K HDMI/USB microscope camera

OpenMicroCam is developed and tested on one camera: the **YIZHAN 4K** HDMI/USB microscope camera, built on the SigmaStar
SSC8836 ("Mercury6") SoC with a GalaxyCore GC8613 image sensor. Every other camera on this platform is at best a
candidate: none is tested, and the same firmware is not proven to run on any other label. One of them, the XHU4003, is
dumped: [its flash and firmware](#a-dumped-camera-not-supported-yizhan-xhu4003) differ from this camera's in ways that
decide what runs on it.

## The tested camera

| mark | value |
|---|---|
| product | sold as «YIZHAN 4K 60MP UHD … HDMI Type-C» digital microscope camera, model **XHU4012** in the listing; the housing reads «YIZHAN 4K ULTRA HD» |
| main board | silkscreen **«oseecam WS03 V5.0 2023.09.16»**; HDMI, SD card and sensor on flat cables (sensor FPC «MIPI 4Lane»); 24 MHz crystal |
| SoC | SigmaStar **SSC8836** (Mercury6, SDK "Tiramisu"), device-tree model `MERCURY6 SSC019A-S01A-S`; 2 × Cortex-A53; 256 MB DRAM. The package marking under the heatsink is not read |
| sensor | GalaxyCore **GC8613**, variant YN (register 0x03f2 = 0x03; chip id 0x03f0 / 0x03f1 = 0x86 / 0x13), I2C bus 1, 7-bit address 0x10. Sellers' listings call it «IMX415» or «IMX415L»; the camera does not carry that Sony part, and the listing's 60 MP is not the sensor's resolution (8 MP, 3840 × 2160). How to tell from a listing: it says «IMX415» or «IMX415L» together with a 1/2.7" sensor size — this camera's listing does [R listing, 2026-11-12] — while Sony's IMX415 is a 1/2.8" part and the GC8613 a 1/2.7" one [S Sony's product flyer; lens and camera datasheets naming the GC8613] |
| flash | 16 MiB SPI NOR, Zbit ZB25VQ128 |
| power | over USB-C, the same port as the data [S owner, 2026-11-12] |
| serial console | a 7-pad group near the J1 connector (RX / GND / 3.3 V; TX on the middle pad), 115200 8N1; the fallback way in ([SHELL-ACCESS.md](SHELL-ACCESS.md)) |
| USB identity, stock | composite device `0ac8:3420`, strings «Linux Foundation» / «Webcam gadget», interface «4K Camera»; UVC camera plus an RNDIS network (camera at 192.168.1.100, a shell over telnet, stock login `root` / `ws123321` [S a public video of this camera; R its hash in the dump's `/etc/shadow`]); with a microSD card in, the stock firmware does not come up on USB as either |

![YIZHAN 4K microscope camera main board oseecam WS03 V5.0, front: SigmaStar SSC8836 under the heatsink, HDMI OUT, SD](images/yizhan-4k-microscope-camera-board-oseecam-ws03-front.jpg)

The main board, front: the silkscreen «oseecam WS03 V5.0 2023.09.16», the SigmaStar SSC8836 under the heatsink, the HDMI OUT
and SD connectors, the 24 MHz crystal, the serial console pads by J1.

![YIZHAN 4K microscope camera main board oseecam WS03, back: SPI NOR flash Zbit ZB25VQ128, MIPI 4Lane sensor connector](images/yizhan-4k-microscope-camera-board-oseecam-ws03-back.jpg)

The back: the 16 MB SPI NOR flash Zbit ZB25VQ128 that holds the firmware, the «MIPI 4Lane» connector of the GC8613 sensor's
flat cable.

More photos of the camera inside: [`images/inside/`](images/inside/).

The stock firmware it was tested with:

| part | build |
|---|---|
| IPL | `MVX4##m6##ga0090c8IPL_###########XVM` |
| U-Boot | 2015.01 «M6», built 2025-06-03 |
| kernel | Linux 4.9.227 `#44 SMP PREEMPT Thu Mar 5 18:01:23 CST 2026`, gcc 9.1.0; release tag `MVX4##M6##gc8e0e527dKL_LX409##[BR:WS_H1605_NOR_8836_IMX662]` |
| MI media stack | `project_commit.7251436 sdk_commit.80327e1 build_time.20220721` |
| stock sensor driver | `MVX3M6__g2029d13af-dirty`, tree `Tiramisu_DLS00V012_8836_UVC`, built 2025-09-20 |
| application version | `/customer/version.txt` = `W11861322604301` |
| NOR image | 16 MiB; its sha256 and every part's: [`stock-parts.tsv`](../tools/install/stock-parts.tsv) |

OpenMicroCam builds against these exact vendor parts: the MI libraries and modules of that build, a kernel with that
module ABI, the GC8613 sensor. [`tools/install/stock-parts.tsv`](../tools/install/stock-parts.tsv) lists every vendor file
and flash region with its checksum, [`firmware/blobs.md`](firmware/blobs.md) what each is; a camera whose files differ is a
different firmware build.

What of the installation ([INSTALL.md](INSTALL.md)) has been tried on this camera:

| step | tried |
|---|---|
| unpack the dump, check it (`unpack-dump.py`, `checkparts.py`) | yes: 227 of 227 files equal to the earlier unpack, 186 of 186 parts same |
| `checkparts.py --camera` | yes |
| `prepare-ktree.sh` | yes: four modules built on it equal in code and data to the ones the camera runs |
| `install.py install` again over the network | yes, on a camera already running OpenMicroCam: check, files (nothing written where the files were the installed ones), flags, bootargs; `demo` refused that camera's development boot script, as it should |
| the stock `demo.sh` with the boot hook, one boot | yes: our modules, `microcamd`; `cam check smoke` passes |
| `MICROCAM-STOCK` with the boot hook, one boot | yes: only the vendor's modules and application loaded; the vendor's menu application was not running and the computer saw no USB device in 3 minutes — with the card in, the stock firmware does not come up on USB |
| `install.py uninstall -n` | yes |
| `install.py dump` over the network | yes, on a camera running OpenMicroCam: the six partitions in 28 s, the camera's second read the same; every region but U-Boot's environment and `/customer` byte-equal to the camera's earlier full dump |
| `install.py uninstall` | yes: the camera back on the stock firmware; with `restore-region.sh customer` after it the whole flash read byte-equal to its first dump |
| on the stock camera, from a fresh clone on a computer set up by [INSTALL.md](INSTALL.md) alone: `install.py dump`, the build, a first `install` | yes: the dump in 9 s over the vendor's USB driver, the stock login taken; the build from an empty toolchain in under 6 minutes; the install in 31 s, `microcamd` running after the reboot |
| over the serial console: `install.py dump --serial`, `restore-region.sh` | yes: the full 16 MB in 17 s, CRC32 and sha256 equal to the first dump; `customer` erased, written and read back in 38 s |
| with a microSD card in, the stock firmware on USB | a storage gadget only (`0525:a4a5`), no camera and no network |
| over the serial console: `install.py access` | not yet |

## A dumped camera, not supported: Yizhan XHU4003

The flash of one XHU4003 was read on 2026-12-30 [R]; nothing of OpenMicroCam has run on it. The model name is the owner's
[S owner]; its marks are the tested camera's platform (SigmaStar «Mercury6», `0ac8:3420`, the same MI build) and, by the version string and the upgrade file name, the same vendor application family [I].

| mark | value |
|---|---|
| USB, no card | `0ac8:3420`, «Linux Foundation» / «Webcam gadget», **UVC only**: two interface groups, control and streaming, no network interface, so there is no telnet and `install.py dump` over USB cannot run [R `lsusb -v`] |
| USB, card in | a storage gadget `0525:a4a5`, as on the tested camera [R] |
| application version | `W1141522601041` — shown in the camera's menu under system information [S owner] and stored in the dump [R]; the same form as the tested camera's `W11861322604301` |
| flash | **SPI NAND**, 128 MiB, not NOR: the SigmaStar NAND header `MSTARSEMIUSFDCIS` at offset 0, ID bytes `C2 12` [R]; a Macronix part [I]; 128 MiB because reads past it returned the last buffer again and the UBI blocks run to 0x7fe0000 [R] |
| partitions | `mtdparts=nand0:768k@0x140000(IPL0),384k(IPL_CUST0),384k(IPL_CUST1),640k(UBOOT0),640k(UBOOT1),256k(ENV0),5m(KERNEL),5m(RECOVERY),5504k(rootfs),1280k(MISC),-(ubi0)` [R, U-Boot's environment in the dump]; `ubi0` starts at 0x14e0000 and holds the volumes `miservice`, `customer`, `config`, `data` [R]; the tested camera has six NOR partitions |
| boot | `bootcmd` tries `KERNEL` first and `RECOVERY` second, each with `rootfs`, by `nand read.e` and `bootm`; the root file system is a RAM disk (`rootfstype=ramfs initrd=…`) with UBI as `ubi0` [R] |
| kernel | Linux 4.9.227 `#99 SMP PREEMPT Thu Aug 14 14:56:12 CST 2025`, gcc 9.1.0; release tag `MVX4##M6##gca234ac8cKL_LX409##[BR:master]` [R]; the tested camera's is `#44` of 2026-03-05, tag `…gc8e0e527dKL_LX409##[BR:WS_H1605_NOR_8836_IMX662]` |
| IPL, U-Boot | `MVX4##m6##g14a884dIPL_###########XVM`, `MVX4##M6##gca234acCM_UBT1501#XVM` [R]; the tested camera's IPL is `…ga0090c8IPL…` |
| MI media stack | `project_commit.7251436 sdk_commit.80327e1` [R] — the build the tested camera has; `project_commit.aa6e4b0` also appears in the dump [R] |
| sensor | the stock `/customer/demo.sh` loads `imx415_MIPI.ko chmap=1 lane_num=4` [R]; the module folder holds `gc8613_MIPI.ko` as well, which is not loaded [R]; so the sensor is a Sony IMX415 [I: the camera works with that driver; not read from the chip] |
| stock sensor module | `imx415_MIPI.ko`, 29,620 B, on the same mhal sensor interface as the GC8613 module: I2C `0x34`, 4 lanes, the clock value 0, 16 register tables (8 linear: 4K 30 and 20 fps, five windows of 3.6 to 6 MP at 30, 1080p at 60; 7 HDR) [R]. Its clock and MIPI-timing registers are the public IMX415 drivers' «891 Mbit/s a lane, 27 MHz input clock» setting [R vs S]: the sensor's clock is 27 MHz. All of it in [`sensor-imx415.md`](firmware/components/sensor-imx415.md) |
| our sensor driver | `kmods/imx415`: built on `kmods/gc8613` from the stock module's behaviour; four modes: the stock 4K30 and 1080p60, a 4K45 and a 2560×1440 window at 60 (the stock `3p6m_30fps` table with a shorter frame), both at the 1485 Mbit/s lane rate from public settings. It compiles against the tested camera's kernel tree, every symbol it imports is one a stock module of this camera imports, and it runs the three modes on the camera [R build, nm, camera]. 4K held 45.0 fps over USB with HDMI off, 42.4 with a 1440p monitor on; 2560×1440 cropped from it held 45.0 with the monitor, and the window mode held 60.0 fps with the monitor and 60.1 without; a 4K mode of 48 fps (417 Mpx/s a line) held 44.8 and 40.2, whatever rate was asked [R camera, 2026-12-30] |
| stock system | the `rootfs` partition is an lzop-compressed cpio archive (initrd, 4,370,737 bytes of 5504 KB) [R]; its `rcS` starts `telnetd`, loads `u_ether` and `usb_f_rndis`, sets `usb0` to 192.168.1.100 and starts `/customer/WS_H`, the vendor application (the tested camera runs `prog_uvc` and `kjd_lvgl`) [R]; `ubi0` holds `/config` (`miservice`) and `/customer` as UBIFS [R] |
| USB gadget | `/customer/usb_otg.sh device` loads `g_webcam.ko … rndis_function_enable=0`; this camera's `g_webcam.ko` has no RNDIS function (it depends on `libcomposite` and `usb_f_uvc` only, with no «rndis» string, no such parameter) [R], so the parameter is ignored [I] and the network is missing in the module, not switched off |
| USB modules | `g_webcam.ko` 11,764 B (the XHU4012's: 12,960 B), `usb_f_uvc.ko` and `udc-msb250x.ko` the same size as the XHU4012's but not the same bytes; `u_ether.ko` and `usb_f_rndis.ko` are on the flash [R vs `tools/install/stock-parts.tsv`]. The gadget's descriptor tables (the MJPEG, H.264 and H.265 formats with seven frames each, the stills, the control chain) are the XHU4012's byte for byte, 4 bytes earlier in `.data` (the RNDIS parameter is missing) [R]; our `kmods/g_webcam` takes them from this module and builds against it: every symbol it imports from a module is exported by this camera's modules [R nm]. Our gadget without the mass-storage LUN loaded on the camera next to this `usb_f_uvc.ko` and enumerated with the two video interfaces and an RNDIS pair; the computer registered the RNDIS device, and `usb0` came up at 192.168.1.100, MTU 400 [R camera, 2026-12-30]. Video through it with the vendor app was not checked. With the LUN (the first build) the gadget did not load: its `fsg_*` symbols come from `usb_f_mass_storage.ko`, which the stock boot does not load [R]. A card in the camera at boot puts the port in the vendor app's USB-disk mode (`g_mass_storage`, the card as a disk): no webcam, no network [R camera] |
| MI libraries | all 15 libraries `microcamd` links are on the camera, in `miservice/lib` and `rootfs/lib`; the 14 MI ones carry `project_commit.7251436 sdk_commit.80327e1`, the tested camera's SDK revision, with another build time, and `libcam_os_wrapper.so` carries none [R]. A `microcamd` linked against them needs every library it lists on the camera and glibc 2.30, which it has; `microcam_sys.ko`, `microcam_canvas.ko`, the IMX415 driver and the full gadget import only symbols that this camera's modules or kernel export [R nm; the kernel's `kallsyms_lookup_name` by its name in the image] |
| USB endpoints | the controller has six: the RNDIS network takes three, the video two, a mass-storage LUN two more: all three together fail to bind (`unable to autoconfigure all endpoints`, then the vendor `usb_f_uvc` crashes in the unwind) [R camera, 2026-12-30] |
| IMX415 modes | 4K30 and the 1080p binned mode at 60 give a right picture under `microcamd`; 1080p streams at 60.00 fps over USB [R camera, 2026-12-30]. The binned mode needs data precision 3 in the sensor handle (1: pink picture on a grey scene, 0: washed out, 2: black), and its line length 0x021b (0x041b, from my own filling of the table, made it run at 30.77 fps). The AE's longest shutter is the frame of the rate asked for: with the stock third of a second a dim scene took 1080p60 down to 17 fps, then 31 [R camera]. The camera's input devices: only the IR receiver `mstar ir`; its buttons are a resistor ladder on the SoC's ADC, `/sys/devices/virtual/mstar/sar/value`, idle 1023, pressed: ok 10, on/off 177, up 291, menu 439, down 747, mode 813–823 [R camera] |
| telnet | `root` / `ws123321` logs in over the USB network with our gadget, a shell with `/dev/pts` mounted by our hook; `uname`: `Linux 4.9.227 #99 SMP PREEMPT Thu Aug 14 14:56:12 CST 2025 armv7l` [R camera, 2026-12-30] |
| the IMX678 fork | `github.com/Scalee/openmicrocam` supports the black YIZHAN 4K (IMX678, SPI NAND, firmware `W1167822507261`) and is the same family of camera [S]: the same `bootargs`, partition table, `bootcmd`, `set.sh` (md5 `d5edba79…`) and boot scripts [R vs its card script and docs], and the same login. Our U-Boot has every command its install card uses: `env import`, `saveenv`, `fatwrite`, `fatload`, `nand read.e`, `bootm`, `sdstar` [R: the decompressed U-Boot]. `rcS` mounts no `/dev/pts` (the `fstab` line is a comment), so a telnet session would be dropped; it runs `ifconfig usb0` once, before the gadget exists [R]. `ota_upgrade_status` is 2 in the dumped environment [R] |
| login | the `root` hash in the dump's `/etc/shadow` is the one of `ws123321`, the tested camera's stock login [R] |
| serial console | not looked at |

What reads this flash: `nand read` in U-Boot works, `sf probe` / `sf read` leave the memory as it was [R]. The card route
(`install.py dump --card --nand`, [INSTALL.md](INSTALL.md)) needs a file `sd_version.txt` on the card: with the card script
alone (two cards, one of 59.5 GB) U-Boot did not run it; with `sd_version.txt` holding a version unlike the camera's it did,
after one restart [R]. That the file is needed is also what an owner of another camera with a closed network reported [S].
The camera's environment held `sdautoupgrade=2` and `ota_upgrade_status=2` after these runs [R]; that our runs set them is
an inference [I].

What differs from the tested camera and so blocks the installation as it is: the flash type and layout (the installer, the
unpacker and `checkparts.py` read NOR), the kernel build (our modules are built against the tested camera's), and the
sensor (an IMX415 by the loaded driver, not the GC8613): our driver for it exists but has not run; `microcamd` finds the loaded sensor driver (GC8613 or IMX415) and takes the IMX415's IQ file `/config/iqfile/iq_file_imx415.bin`, which the stock app loads [R], its policy for this camera (`camera/xhu4003/policy.toml`) uses only the two stock modes, whose timing is known, and is checked against the driver's mode list by a test; the install is `tools/install/xhu4003.py`. None of it has run on the camera.

## Candidates — not tested

Cameras that share the platform or the maker. None is tested; listed so owners know where to look, not as supported.

| camera | what it shares | what differs or is unknown |
|---|---|---|
| OSEECAM H1605 / H1605-C (the board maker's own 4K HDMI + USB camera) | the kernel's release tag names `WS_H1605`; the same USB resolution list | the H1605-C page names a Sony sensor |
| Yizhan XHU4006 | the same vendor application and MI SDK build, the same «Mercury6» machine | IMX678 sensor, SPI NAND flash, another board |
| PHONEFIX «4K-C1» and other listings with the same specification text (42 × 42 × 46 mm, 1/2.7", 4K30 HDMI) | the listing text and the housing | board not seen |

What a camera with another label but the same board would most likely differ in: the sensor (another driver and IQ file),
the flash type and layout (NAND boards use another loader), the MI build (struct sizes and ids change) and the kernel
build (our modules would not load). `tools/install/checkparts.py` on a dump of it tells which.
