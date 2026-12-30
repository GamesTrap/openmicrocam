#!/usr/bin/env python3
"""The IMX415 driver's sensor modes: each mode's register table, built from the tables in tables/ and our changes to
them, and what the driver and microcamd need to know of the mode.

usage: modes.py > modes.h   the C data the driver is built with (Kbuild runs it), the mode list it shows microcamd
                            among them (/sys/module/drv_ms_cus_imx415_MIPI/parameters/modes)
       modes.py list        that mode list (the host tests read it)

Facts are computed from the tables: the frame length (VMAX, 0x3024..0x3026) and the exposure the table leaves (VMAX minus
SHR0, 0x3050..0x3052). The mode list states what is ours to choose: the name (microcamd's identity of the mode), the sizes,
the rate, the line period.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAUSE = 0xffff  # a table entry that waits its value in ms
CLOCK = 74.25e6  # what VMAX and HMAX count


def table(file, section):
    """[(reg, value)] of a section of tables/<file>.txt; `pause MS` becomes (PAUSE, MS)."""
    out, cur = [], None
    for line in open(os.path.join(HERE, 'tables', file + '.txt')):
        line = line.split('#')[0].strip()
        if not line:
            continue
        if line.startswith('['):
            cur = line[1:-1]
        elif cur == section:
            a, b = line.split()
            out.append((PAUSE, int(b)) if a == 'pause' else (int(a, 16), int(b, 16)))
    assert out, f'{file} [{section}] empty'
    return out


def word(t, reg, n):
    """The n-byte little-endian value of the registers reg…, which the table must write."""
    d = {a: b for a, b in t if a != PAUSE}
    return sum(d[reg + k] << 8 * k for k in range(n))


def put(t, regs):
    """Every write of these registers takes the new value; each must be in the table."""
    seen = set()
    out = []
    for a, b in t:
        out.append((a, regs.get(a, b)) if a in regs else (a, b))
        seen.add(a)
    for a, b in regs.items():
        assert a in seen, f'{a:04x} is not in the table'
    return out


# The registers every mode writes whole: the pixel addition (0x3020..0x3022, 0x30d9, 0x30da), the frame length VMAX, the line
# length HMAX and the shutter SHR0. A stock table leaves the bytes it does not change to the sensor's reset value, which a
# driver that changes mode and frame length at run time cannot rely on. The values for the full readout: the stock 4K30
# table's where it has them, and for the stock 1080p60 table's gaps: the frame length's high byte 0x3025 = 0x08 (its 0x08f8 lines
# of 7259 ns are 60 fps) and the line length's 0x3029 = 0x02 (its 0x021b = 539 clocks of 74.25 MHz are the 7259 ns the stock
# driver reports; 0x04, which I first took for the reset value, made the line twice as long and the mode run at 30.77 fps
# [R: XHU4003, 2026-12-30]), and 0x30d9 = 0x06 as the global setting of Rockchip's driver for this sensor writes it [S].
WHOLE = (0x3020, 0x3021, 0x3022, 0x3024, 0x3025, 0x3026, 0x3028, 0x3029, 0x30d9, 0x30da, 0x3050, 0x3051, 0x3052)
FULL = {0x3020: 0, 0x3021: 0, 0x3022: 0, 0x3024: 0xca, 0x3025: 0x08, 0x3026: 0, 0x3029: 0x02, 0x30d9: 0x06, 0x30da: 0, 0x3051: 0, 0x3052: 0}


def complete(t):
    """The table with the registers of WHOLE it lacks written, each right after the nearest lower register it writes."""
    have = {a for a, _ in t}
    for reg in WHOLE:
        if reg not in have:
            k = max(i for i, (a, _) in enumerate(t) if a != PAUSE and a < reg)
            t = t[:k + 1] + [(reg, FULL[reg])] + t[k + 1:]
            have.add(reg)
    return t


def vmax_hmax(t, vmax, hmax):
    return put(t, {0x3024: vmax & 0xff, 0x3025: vmax >> 8 & 0xff, 0x3028: hmax & 0xff, 0x3029: hmax >> 8})


STOCK_4K30 = complete(table('stock', '4k30'))
STOCK_1080P60 = complete(table('stock', '1080p60-binned'))
STOCK_WINDOW_1440P = complete(table('stock', '3p6m-window'))   # no VMAX of its own: the sensor's default 2250 (0x3024 = 0xca)
LANE_1485 = {a: b for a, b in table('public', 'lane-1485')}


class Mode:
    def __init__(self, name, t, size, out, fps, line_ns, cls, precision=1):
        self.precision = precision
        self.name, self.table, self.width, self.height = name, t, *size
        self.out_width, self.out_height, self.max_fps, self.line_ns, self.cls = *out, fps, line_ns, cls
        self.frame_lines = word(t, 0x3024, 3)
        self.expo = self.frame_lines - word(t, 0x3050, 3)  # the exposure the table leaves
        rate = 1e9 / (self.line_ns * self.frame_lines)
        # the line length the table writes must be the line period stated (HMAX counts 74.25 MHz clocks)
        assert len(name) <= 31 and abs(rate - fps) < 1.5, (name, rate)
        assert abs(word(t, 0x3028, 2) * 1e9 / CLOCK - line_ns) < 0.01 * line_ns, (name, word(t, 0x3028, 2), line_ns)


def fast_window(hmax, vmax):
    """The 2592x1470 window (the stock 3p6m table) at the 1485 Mbit/s lane rate, a line of `hmax` clocks, a frame of `vmax`."""
    return put(vmax_hmax(STOCK_WINDOW_1440P, vmax, hmax), LANE_1485)


def fast_4k(hmax):
    """The 4K readout at the 1485 Mbit/s lane rate, one line of `hmax` clocks."""
    return put(vmax_hmax(STOCK_4K30, 2250, hmax), LANE_1485)


# Index 0 is the stock 4K30: the mode a daemon runs when the driver gives no mode list.
# The first two are what the stock driver has [R]: its line period for the 1080p mode is the one it reports. The others are
# the readout at the lane rate a faster line needs.
MODES = [
    Mode('3840x2160@30 stock', STOCK_4K30, (3840, 2160), (3864, 2192), 30, round(1100e9 / CLOCK), 'full'),
    # Precision 3: with 0, 1 or 2 the picture of this mode is pink (0: washed out, 2: black) and with 3 it is as grey as the
    # 4K mode's, same brightness, on a grey scene [R: XHU4003, 2026-12-30]; the 4K mode runs with 1.
    Mode('1920x1080@60 stock', STOCK_1080P60, (1920, 1080), (1920, 1080), 60, 7259, 'binned', precision=3),
    # The ISP takes about one pixel a clock while a line comes in: some 432 Mpx/s at its stock 432 MHz. On the IMX678 camera
    # of the same SoC a 4K mode of 421 Mpx/s ran and one of 434 Mpx/s overflowed on every frame [S: docs/IMX678.md of
    # github.com/Scalee/openmicrocam]. On this camera a 4K line of 3864 px in 9266 ns (417 Mpx/s, 48 fps) ran with no overflow
    # but the stream held 44.8 fps with HDMI off and 40.2 with a 1440p monitor, whatever rate was asked [R: XHU4003,
    # 2026-12-30]. This mode: 3864 px in 9873 ns = 391 Mpx/s; a 4K60 line (3864 px in 7273 ns, 531) is far past the ceiling,
    # which is why there is none.
    Mode('3840x2160@45 1485M', fast_4k(733), (3840, 2160), (3864, 2192), 45, round(733e9 / CLOCK), 'full'),
    # The window of 2560x1440 (narrower field of view: 2592 of the sensor's 3864 columns): its line of 2592 px takes 4.4 us at
    # 1485 Mbit/s a lane; 700 clocks (9.43 us, 275 Mpx/s) and 1768 lines make 60 fps.
    Mode('2560x1440@60 1485M crop', fast_window(700, 1768), (2560, 1440), (2592, 1470), 60, round(700e9 / CLOCK), 'crop'),
]
MIN_FPS = 3  # the stock driver's
CROP = 2  # its crop_x and crop_y of every resolution


def gain_table():
    """The total gain (1024 = 1×) of each analog step, 0.3 dB a step, 0 … 240 (72 dB)."""
    return [round(1024 * 10 ** (0.3 * n / 20)) for n in range(241)]


def header():
    out = ['/* Generated by modes.py from the tables in tables/; do not edit. */']
    for i, m in enumerate(MODES):
        out.append(f'static const struct reg mode{i}_regs[] = {{')
        regs = [f'{{0x{a:04x}, 0x{b:02x}}},' for a, b in m.table]
        out += ['\t' + ' '.join(regs[k:k + 6]) for k in range(0, len(regs), 6)]
        out.append('};')
    out.append('static const struct mode modes[] = {')
    for i, m in enumerate(MODES):
        out.append(f'\t{{ "{m.name}", mode{i}_regs, ARRAY_SIZE(mode{i}_regs), {m.width}, {m.height}, {m.out_width}, '
                   f'{m.out_height}, {m.max_fps}, {m.line_ns}, {m.frame_lines}, {m.expo}, {m.precision} }},')
    out.append('};')
    g = gain_table()
    out.append(f'static const u32 gain_table[{len(g)}] = {{')
    out += ['\t' + ', '.join(str(x) for x in g[k:k + 8]) + ',' for k in range(0, len(g), 8)]
    out.append('};')
    out.append('static const char mode_list[] =')
    out += ['\t"' + l.replace('"', '\\"') + '\\n"' for l in mode_list().splitlines()]
    out.append(';')
    return '\n'.join(out) + '\n'


def mode_list():
    """The mode list the loaded driver shows microcamd (parameter `modes`): what the MI API does not give, a mode a line,
    identity = name."""
    out = ['schema = 1', 'mode = [']
    for m in MODES:
        out.append(f'{{name = "{m.name}", width = {m.width}, height = {m.height}, max_fps = {m.max_fps}, '
                   f'min_fps = {MIN_FPS}, line_ns = {m.line_ns}, frame_lines = {m.frame_lines}, lanes = 4, '
                   f'class = "{m.cls}", fps_pinned = false}},')
    text = '\n'.join(out + [']', ''])
    assert len(text) < 4000, 'a module parameter shows at most a page'
    return text


if __name__ == '__main__':
    if sys.argv[1:] == ['list']:
        sys.stdout.write(mode_list())
    elif len(sys.argv) == 1:
        sys.stdout.write(header())
    else:
        sys.exit('usage: modes.py > modes.h | modes.py list')
