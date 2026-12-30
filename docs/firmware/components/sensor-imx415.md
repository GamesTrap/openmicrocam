# sensor-imx415 — the XHU4003's stock sensor driver `imx415_MIPI.ko`

The loadable module that drives the Sony IMX415 of the Yizhan XHU4003, a camera whose firmware is not the tested
camera's ([`../../HARDWARE.md`](../../HARDWARE.md)). It sits on the same mhal sensor interface as `gc8613_MIPI.ko`
([`sensor-gc8613.md`](sensor-gc8613.md), [`mhal-csi-snr.md`](mhal-csi-snr.md) §2); this document states what this module
puts there and does, as far as our driver `kmods/imx415` depends on it. Tags: **[R]** read from the module, **[S]** stated by
a public source, **[I]** inference.

Binary [R]: `/config/modules/4.9.227/imx415_MIPI.ko` of the XHU4003's flash, 29,620 B, sha256
`d87f5645501cf81cb03a891acc9060e8bebc05c064f2ec93e6732f707dcccddd`, ELF32 ARM relocatable, not stripped, module name
`drv_ms_cus_imx415_MIPI`, description «Sensor_IMX415_HDR», vermagic `4.9.227 SMP preempt mod_unload ARMv7 thumb2 p2v8`.
Parameters: `lane_num`, `hdr_lane_num`, `i2c_slave_id`, `chmap`, `mclk`, `sensor_module_version`; the boot script loads it
with `chmap=1 lane_num=4`. It requests the interface versions 2.x / 2.1 / 1.1 and registers a linear sensor driver and, by its symbol names, two HDR
(DOL) plane drivers [I] per pad.

## 1. The handle it fills [R]

I2C: mode normal, format A16D8, 300 kHz, address `0x34` (8-bit form). Both pin polarities 1; ISP outside the sensor; bus
MIPI; precision 1; conversion 4; Bayer value 3; 4 lanes; MIPI format 1; gain and shutter delay 2 frames, one control each;
`min_gain` 1024; the clock value is 0, which `power_on` hands to `mclk()` (the GC8613 module's is 10 = 24 MHz); [I] 0 is
27 MHz, which the register tables confirm (§3). Resolutions: eight entries, each with the window the ISP takes, the frame
the sensor sends, the rates, and crop 2 / 2.

| index | table | window | sensor frame | rate | VMAX | line period |
|---|---|---|---|---|---|---|
| 0 | `8m_20fps` | 3840 × 2160 | 3860 × 2250 | 20 | 2813 | 17778 ns |
| 1 | `6m_30fps` | 3072 × 2048 | 3096 × 2190 | 30 | 2250 | 14815 ns |
| 2 | `5p3m_30fps` | 3072 × 1728 | 3096 × 1758 | 30 | 2250 | 14815 ns |
| 3 | `5m_30fps` | 2592 × 1944 | 2616 × 1974 | 30 | 2144 | 15547 ns |
| 4 | `4p8m_30fps` | 2944 × 1656 | 2976 × 1686 | 30 | 2250 | 14815 ns |
| 5 | `3p6m_30fps` | 2560 × 1440 | 2592 × 1470 | 30 | 2250 | 14815 ns |
| 6 | `2m_60fps` | 1920 × 1080 | 1920 × 1080 | 60 | 2296 | 7259 ns |
| 7 | `8m_30fps` | 3840 × 2160 | 3864 × 2192 | 30 | 2250 | 14815 ns |

The rates, frame lengths and line periods are those of `pCus_SetVideoRes`; the sensor frame of index 0 is not the readout
the `8m_20fps` table makes [I: a vendor table error]. HDR modes (seven tables) exist for a second and third exposure; the
camera's application is not known to use them.

## 2. Power, id, runtime [R]

- `power_on`: power-down line to its polarity, reset line to its polarity, CSI pads, CSI clock 216 MHz, lanes, long
  packets `0x1c00`; power-down released, 40 ms, reset released, 1 µs, clock on, 20 µs. `power_off`: both lines asserted,
  clock off, CSI clock off.
- `get_id`: registers `0x3f12`, `0x3f13`, up to four tries; accepts `0x14` and `0x75` (the public drivers read the chip id
  0x514 from `0x3f12/13`, low 12 bits [S]).
- AE limits: shutter 1 µs to 333,333 µs, step the line period; gain 1024 to `0x3e3400` (72 dB). Gain: 200 · log10(gain /
  1024) divided by 3 is the step, written to `0x3090/0x3091`; frame notify writes with `0x3001` = 1 and 0 around them;
  orientation is read from `0x3030`. The frame length VMAX is `0x3024..0x3026`, the shutter SHR0 `0x3050..0x3052`.

## 3. The register tables [R]

Sixteen tables of `{u16 register, u16 value}`; register `0xffff` waits the value in ms. Linear: 107 to 117 entries each;
HDR: 109 to 123. The 8 MP 30 fps table (`kmods/imx415/tables/stock.txt`, `[4k30]`) starts with standby and master stop,
writes the clock registers, the frame and line length (VMAX 2250, HMAX 1100 — 74.25 MHz at 30 fps by arithmetic), the
sensor's undocumented settings, the MIPI timing, waits 36 ms, starts the master, waits 16 ms, ends standby. Its clock
registers (`0x3008`, `0x300a`, `0x3033`, `0x3116`, `0x3118`, `0x311a`, `0x311e`, `0x4004`, `0x400c`, `0x4074`) and its timing
registers (`0x4018..0x4028`) are, value for value, the «891 Mbit/s lane rate, 27 MHz input clock» row and the 891 Mbit/s
timing of the Linux kernel's `imx415.c` [S]: the sensor's clock is 27 MHz and each lane runs 891 Mbit/s. The windowed
tables differ from it in `0x301c` and `0x3040..0x3047`, the 2 MP table in `0x3020..0x3022`, `0x30d9`, `0x30da`, VMAX and HMAX.
A stock table leaves the bytes it does not write to the sensor's reset value, so a table is only complete after a reset;
`kmods/imx415` writes the registers of the pixel addition and of VMAX, HMAX and SHR0 in every mode. The 1080p table has
`0x3028 = 0x1b` and no high byte: 0x021b clocks of 74.25 MHz are the 7259 ns line the stock driver reports; the bytes read back
as 0x041b made it run at 30.77 fps [R: XHU4003]. That mode needs data precision 3 in the handle (1 gives a pink picture on a
grey scene) [R: XHU4003].
The 3p6m window table (`tables/stock.txt`, `[3p6m-window]`) is the 4K30 table with `0x301c = 4` and the window `0x3040..0x3047`
(start pixel 636, width 2592, start row 720, height 2940 half-lines) and no VMAX: the sensor's default 2250 lines. The driver's
2560×1440 mode at 60 fps writes HMAX 700 and VMAX 1768 into it, with the 1485 Mbit/s lane settings; the registers read back as
written and the stream held 60.0 fps [R: XHU4003].

## 4. What public sources add [S]

The Linux kernel's `imx415.c` carries the register map (`0x3001` hold, `0x3030` reverse, `0x3050` SHR0, `0x3090` gain, `0x301c`
window mode, `0x3022` addition mode), the clock row of every lane rate (594 to 2376 Mbit/s) for 24, 27, 37.125, 72 and 74.25
MHz, and the MIPI timing of 720, 891 and 1440 Mbit/s; Rockchip's `imx415.c` the timing of 1485 and 1782 Mbit/s in its HDR
settings. Neither has a linear 4K setting above 30 fps at 891 Mbit/s; the kernel's list puts the least line length for 4
lanes at 1100 clocks at 891 and 533 at 1440 Mbit/s.
