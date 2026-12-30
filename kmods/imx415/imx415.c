// SPDX-License-Identifier: MIT-0 OR GPL-2.0
/*
 * IMX415 sensor driver of the YIZHAN XHU4003 camera (SigmaStar SSC8836 / Mercury6), in place of the camera's stock
 * imx415_MIPI.ko (docs/firmware/components/sensor-imx415.md): the sensor modes microcamd runs (modes.py), the AE's
 * shutter, gain and frame rate, the orientation, behind mhal's sensor-driver interface (../mhal_sensor.h). Built on
 * ../gc8613; it has not run on a camera.
 *
 * The sensor, Sony IMX415: I2C at 0x34 (8-bit form) with 16-bit register addresses, MIPI CSI-2 RAW10, 27 MHz INCK.
 * - Frame length VMAX (0x3024..0x3026, 20 bits) and shutter SHR0 (0x3050..0x3052) count lines of HMAX clocks of
 *   74.25 MHz; the exposure is VMAX - SHR0, so SHR0 follows every change of either.
 * - Gain: 0x3090/0x3091, 0.3 dB a step, 0 .. 240.
 * - Mirror and flip: 0x3030 bit 0 and bit 1.
 * - REGHOLD (0x3001): the writes between hold = 1 and hold = 0 take effect together at the next frame start.
 * What changes at run time is written at the frame-start notify, so a frame never starts half-programmed.
 */
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/delay.h>
#include <linux/math64.h>
#include "mhal_sensor.h"

struct mode {
	const char *name;
	const struct reg *regs;
	u16 n_regs;
	u16 width, height;		/* the window the ISP takes */
	u16 out_width, out_height;	/* the frame the sensor sends */
	u8 max_fps;
	u32 line_ns;			/* a line of the frame length: the shutter's step */
	u32 frame_lines;		/* VMAX at max_fps */
	u32 expo;			/* the exposure the table leaves, lines */
	u32 precision;			/* the data precision the ISP is told (mhal's value: 1 for the full readout, 3 for the binned one) */
};

#define PAUSE 0xffff		/* a table entry that waits its value in ms */
#include "modes.h"

#define MIN_FPS		3	/* the stock driver's */
#define CROP		2	/* its crop_x and crop_y of every resolution */
#define EXPO_MARGIN	8	/* SHR0's least: lines of a frame the exposure leaves free */
#define EXPO_MIN	4	/* the exposure's least, lines */
#define LINES_MAX	0xfffff	/* the frame length's field */
/* the AE range the camera's ISP tuning was made with: the stock driver's */
#define SHUTTER_MIN_US	1
#define SHUTTER_MAX_US	333333
#define GAIN_MIN	1024
#define GAIN_MAX	0x3e3400	/* 72 dB */
#define GAIN_STEPS	ARRAY_SIZE(gain_table)
#define NO_GAIN		0xffff

/* the sensor's settings that change at run time */
struct ae {
	u32 frame;		/* frame length, lines */
	u32 expo;		/* exposure, lines */
	u16 gain;		/* analog step, 0.3 dB each; NO_GAIN: the sensor's own until the AE sets one */
};

struct imx415 {
	const struct mode *mode;
	u32 fps;		/* as set_fps got it (×1000 when it came so); 0 = the mode's */
	u32 rate_frame;		/* the frame length the rate asks for */
	u32 shutter_us;		/* the AE's shutter; 0: the table's exposure until the AE sets one */
	struct ae want;		/* what the next frame is to run with */
	struct ae sent;		/* what the sensor has */
	u8 orient;		/* bit 0 mirror, bit 1 flip */
	bool orient_due;
};

static int chmap;
module_param(chmap, int, 0444);
MODULE_PARM_DESC(chmap, "sensor pads to drive, a bit each");
static int i2c_slave_id;
module_param(i2c_slave_id, int, 0444);
MODULE_PARM_DESC(i2c_slave_id, "per pad, a byte each: the I2C slave id mhal uses");
/* the camera's boot script loads the sensor driver with lane_num=4; the sensor has its four lanes in every mode */
static int lane_num;
module_param(lane_num, int, 0444);
MODULE_PARM_DESC(lane_num, "accepted and unused: the sensor runs four lanes");

/* live: a rate in fps or a frame length in lines for the running mode from the next frame (never shorter than the
 * mode's frame); 0 once taken */
static int fps_live, vts_live;
module_param(fps_live, int, 0644);
module_param(vts_live, int, 0644);
/* what the sensor runs with: frame length, exposure lines, total gain (1024 = 1×) */
static uint ae_vts, ae_expo_lines, ae_gain;
module_param(ae_vts, uint, 0444);
module_param(ae_expo_lines, uint, 0444);
module_param(ae_gain, uint, 0444);
/* live register access at the next frame: write 0xRRRRVV to reg_poke (register RRRR := VV), 0xRRRR to reg_peek (its
 * value then in reg_peek_val, -2 when the read failed) */
static int reg_poke = -1, reg_peek = -1, reg_peek_val = -1;
module_param(reg_poke, int, 0644);
module_param(reg_peek, int, 0644);
module_param(reg_peek_val, int, 0444);

/* the mode list microcamd reads at start (modes.py writes it into modes.h with the register tables): read-only */
static int mode_list_get(char *buf, const struct kernel_param *kp)
{
	return scnprintf(buf, PAGE_SIZE, "%s", mode_list);
}

static int mode_list_set(const char *val, const struct kernel_param *kp)
{
	return -EPERM;
}

static const struct kernel_param_ops mode_list_ops = { .set = mode_list_set, .get = mode_list_get };
module_param_cb(modes, &mode_list_ops, NULL, 0444);
MODULE_PARM_DESC(modes, "the driver's modes as microcamd reads them");

static struct imx415 *pads[4];

static struct imx415 *of(struct snr_handle *h)
{
	return h->priv;
}

static int wr(struct snr_handle *h, u16 reg, u8 val)
{
	return h->i2c->write(h->i2c, &h->i2c_cfg, reg, val);
}

static int wr_all(struct snr_handle *h, const struct reg *w, u32 n)
{
	return h->i2c->write_array(h->i2c, &h->i2c_cfg, (struct reg *)w, n);
}

/* ---- power ---- */

/* The stock driver's sequence, which the board is known to power the sensor with: both lines asserted and the CSI receiver
 * ready for the mode's lanes before the sensor can send, the power-down line let go, 40 ms, the reset line let go, then the
 * clock. The lines' polarities are the handle's. */
static int power_on(struct snr_handle *h, u32 pad)
{
	struct snr_if *p = h->pads;

	p->power_down(pad, h->pwdn_pol);
	p->reset(pad, h->reset_pol);
	p->set_pads(pad, h->bus, h->mipi_lanes);
	p->csi_clock(pad, CSI_CLK_216M);
	p->csi_lanes(pad, h->mipi_lanes, 1);
	p->csi_packets(pad, 0, 0x1c00, 0);	/* RAW8, RAW10 and RAW12 long packets */
	p->power_down(pad, !h->pwdn_pol);
	msleep(40);
	p->reset(pad, !h->reset_pol);
	udelay(1);
	p->mclk(pad, 1, h->mclk);
	udelay(20);
	return 0;
}

static int power_off(struct snr_handle *h, u32 pad)
{
	struct snr_if *p = h->pads;

	p->power_down(pad, h->pwdn_pol);
	p->reset(pad, h->reset_pol);
	p->mclk(pad, 0, h->mclk);
	p->csi_clock(pad, CSI_CLK_OFF);
	h->orient = ORIENT_NORMAL;
	return 0;
}

/* the chip's id (0x3f12 = 0x14, 0x3f13 = 0x?5), as the stock driver asks it; the id handed back is 0x514 */
static int get_id(struct snr_handle *h, u32 *id)
{
	struct reg r[2] = { { 0x3f12 }, { 0x3f13 } };
	int tries;

	*id = 0;
	for (tries = 4; h->i2c->read_array(h->i2c, &h->i2c_cfg, r, 2); msleep(1))
		if (!--tries)
			return -1;
	if ((r[0].val & 0xff) != 0x14 || (r[1].val & 0x0f) != 0x05)
		return -1;
	*id = 0x514;
	return 0;
}

/* ---- modes ---- */

static u32 lines_per_second(const struct mode *m)
{
	return 1000000000u / m->line_ns;
}

/* the frame the rate asks for, stretched when the exposure needs more */
static void frame_for_expo(struct imx415 *s)
{
	u32 f = s->rate_frame;

	if (s->want.expo + EXPO_MARGIN > f)
		f = s->want.expo + EXPO_MARGIN;
	s->want.frame = min_t(u32, f, LINES_MAX);
}

/* the shutter in the mode's lines, stretching the frame when it is longer than the rate allows */
static void expo_from_shutter(struct imx415 *s)
{
	const struct mode *m = s->mode;
	/* no exposure is 4 s long: the clamp keeps the product in 32 bits */
	u32 lines = s->shutter_us ? max(min(s->shutter_us, 4000000u) * 1000 / m->line_ns, 1u) : m->expo;

	s->want.expo = clamp_t(u32, lines, EXPO_MIN, LINES_MAX - EXPO_MARGIN);
	frame_for_expo(s);
}

/* the mode's table: every write tried three times, the table given up at a write that fails thrice */
static int init(struct snr_handle *h)
{
	struct imx415 *s = of(h);
	const struct mode *m = s->mode;
	int i, tries;

	for (i = 0; i < m->n_regs; i++) {
		if (m->regs[i].reg == PAUSE) {
			msleep(m->regs[i].val);
			continue;
		}
		for (tries = 3; wr(h, m->regs[i].reg, m->regs[i].val); )
			if (!--tries) {
				pr_err("imx415: %s: write %d of %d failed\n", m->name, i, m->n_regs);
				return -1;
			}
	}
	/* what the table left; the AE's settings go out at the next frame */
	s->sent = (struct ae){ m->frame_lines, m->expo, NO_GAIN };
	ae_vts = m->frame_lines;
	ae_expo_lines = m->expo;
	return 0;
}

static void use_mode(struct snr_handle *h, u32 i)
{
	struct imx415 *s = of(h);

	s->mode = &modes[i];
	s->fps = 0;
	s->rate_frame = modes[i].frame_lines;
	expo_from_shutter(s);
	h->cur_res = i;
	h->mipi_lanes = 4;		/* power_on and mhal read it */
	h->precision = modes[i].precision;
}

static int set_res(struct snr_handle *h, u32 i)
{
	if (i >= ARRAY_SIZE(modes))
		return -1;
	use_mode(h, i);
	pr_info("imx415: mode %u %s\n", i, modes[i].name);
	return 0;
}

static int res_count(struct snr_handle *h, u32 *n)
{
	*n = h->n_res;
	return 0;
}

static int get_res(struct snr_handle *h, u32 i, struct snr_res **res)
{
	if (i >= h->n_res)
		return -1;
	*res = &h->res[i];
	return 0;
}

static int get_cur_res(struct snr_handle *h, u32 *i, struct snr_res **res)
{
	*i = h->cur_res;
	return get_res(h, h->cur_res, res);
}

/* ---- AE: frame length, exposure, gain ---- */

static int get_fps(struct snr_handle *h)
{
	struct imx415 *s = of(h);

	return s->fps ? s->fps : s->mode->max_fps;
}

/* the rate the ISP asks, in fps or in thousandths of one, by the frame length */
static int set_fps(struct snr_handle *h, u32 fps)
{
	struct imx415 *s = of(h);
	const struct mode *m = s->mode;
	u32 milli = fps >= 1000 ? fps : fps * 1000;

	if (milli < MIN_FPS * 1000 || milli > m->max_fps * 1000)
		return -1;
	s->fps = fps;
	s->rate_frame = min_t(u32, lines_per_second(m) * 1000 / milli, LINES_MAX);
	frame_for_expo(s);
	return 0;
}

static int get_shutter(struct snr_handle *h, u32 *us)
{
	struct imx415 *s = of(h);

	*us = div_u64((u64)s->want.expo * s->mode->line_ns, 1000);
	return 0;
}

static int set_shutter(struct snr_handle *h, u32 us)
{
	struct imx415 *s = of(h);

	s->shutter_us = max(us, 1u);
	expo_from_shutter(s);
	return 0;
}

/* The longest shutter the AE may take: the frame of the rate asked for, less the margin. A longer one stretches the frame and
 * the stream runs slower than the host asked (a dim scene took a 60 fps mode down to 17 fps); the AE then raises the gain. */
static u32 rate_shutter_ns(const struct imx415 *s)
{
	u64 ns = (u64)(s->rate_frame - EXPO_MARGIN) * s->mode->line_ns;

	return min_t(u64, ns, (u64)SHUTTER_MAX_US * 1000);
}

static int shutter_range(struct snr_handle *h, u32 *min, u32 *max)
{
	*min = SHUTTER_MIN_US;
	*max = rate_shutter_ns(of(h)) / 1000;
	return 0;
}

static int shutter_info(struct snr_handle *h, u32 *info)
{
	struct imx415 *s = of(h);

	/* {length (untouched), max, min, step} in ns */
	info[1] = rate_shutter_ns(s);	/* the stock driver's is a third of a second */
	info[2] = s->mode->line_ns;
	info[3] = s->mode->line_ns;
	return 0;
}

static int get_gain(struct snr_handle *h, u32 *gain)
{
	struct imx415 *s = of(h);

	*gain = s->want.gain == NO_GAIN ? GAIN_MIN : gain_table[s->want.gain];
	return 0;
}

/* the highest analog step not above the gain: 20·log10(gain / 1024) / 0.3 dB, rounded down, as the stock driver does */
static int set_gain(struct snr_handle *h, u32 gain)
{
	struct imx415 *s = of(h);
	u16 k = 0;

	gain = clamp_t(u32, gain, GAIN_MIN, GAIN_MAX);
	while (k + 1 < GAIN_STEPS && gain_table[k + 1] <= gain)
		k++;
	s->want.gain = k;
	return 0;
}

static int gain_range(struct snr_handle *h, u32 *min, u32 *max)
{
	*min = GAIN_MIN;
	*max = GAIN_MAX;
	return 0;
}

/* what changed, in one hold: the frame length, the shutter (it follows the frame length), the gain */
static void send_ae(struct snr_handle *h, const struct ae *a, const struct ae *o)
{
	struct reg w[10];
	u32 shr = a->frame - a->expo;
	int n = 0;

	w[n++] = (struct reg){ 0x3001, 1 };
	if (a->frame != o->frame) {
		w[n++] = (struct reg){ 0x3024, a->frame & 0xff };
		w[n++] = (struct reg){ 0x3025, a->frame >> 8 & 0xff };
		w[n++] = (struct reg){ 0x3026, a->frame >> 16 & 0x0f };
	}
	if (a->frame != o->frame || a->expo != o->expo) {
		w[n++] = (struct reg){ 0x3050, shr & 0xff };
		w[n++] = (struct reg){ 0x3051, shr >> 8 & 0xff };
		w[n++] = (struct reg){ 0x3052, shr >> 16 & 0x0f };
	}
	if (a->gain != NO_GAIN && a->gain != o->gain) {
		w[n++] = (struct reg){ 0x3090, a->gain & 0xff };
		w[n++] = (struct reg){ 0x3091, a->gain >> 8 };
	}
	w[n++] = (struct reg){ 0x3001, 0 };
	wr_all(h, w, n);
	ae_vts = a->frame;
	ae_expo_lines = a->expo;
	ae_gain = a->gain == NO_GAIN ? GAIN_MIN : gain_table[a->gain];
}

/* mirror and flip: 0x3030 bit 0 and bit 1. The Bayer pattern under them is not known to stay (the handle keeps the
 * stock driver's, for the unflipped sensor) */
static void send_orient(struct snr_handle *h, u8 o)
{
	const struct reg w[3] = { { 0x3001, 1 }, { 0x3030, (o & 1) | (o & 2) }, { 0x3001, 0 } };

	wr_all(h, w, 3);
}

static int get_orient(struct snr_handle *h, u32 *orient)
{
	*orient = of(h)->orient;
	return 0;
}

static int set_orient(struct snr_handle *h, u32 orient)
{
	struct imx415 *s = of(h);

	if (orient > ORIENT_MIRROR_FLIP)
		return 0;
	s->orient = orient;
	s->orient_due = true;
	return 0;
}

static void live_knobs(struct snr_handle *h)
{
	struct imx415 *s = of(h);
	const struct mode *m = s->mode;
	u32 f = 0;

	if (fps_live > 0) {
		f = lines_per_second(m) / fps_live;
		fps_live = 0;
	} else if (vts_live > EXPO_MARGIN) {
		f = vts_live;
		vts_live = 0;
	}
	if (!f)
		return;
	s->rate_frame = clamp_t(u32, f, m->frame_lines, LINES_MAX);
	expo_from_shutter(s);
}

static void peek_poke(struct snr_handle *h)
{
	int v;

	if (reg_poke >= 0) {
		v = reg_poke;
		reg_poke = -1;
		wr(h, v >> 8 & 0xffff, v & 0xff);
	}
	if (reg_peek >= 0) {
		struct reg r = { reg_peek & 0xffff };

		reg_peek = -1;
		reg_peek_val = h->i2c->read_array(h->i2c, &h->i2c_cfg, &r, 1) ? -2 : r.val;
	}
}

/* a frame has started: what changed goes to the sensor now, held so that it all lands at one frame start */
static int frame_notify(struct snr_handle *h, u32 status)
{
	struct imx415 *s = of(h);
	struct ae *w = &s->want, *o = &s->sent;

	if (status != FRAME_ACTIVE)
		return 0;
	live_knobs(h);
	if (s->orient_due) {
		send_orient(h, s->orient);
		s->orient_due = false;
	}
	if (w->frame != o->frame || w->expo != o->expo || (w->gain != NO_GAIN && w->gain != o->gain))
		send_ae(h, w, o);
	*o = *w;
	peek_poke(h);
	return 0;
}

static int nothing(struct snr_handle *h)
{
	return 0;
}

static int no_pattern(struct snr_handle *h, u32 mode)
{
	return 0;
}

static int no_linearity(struct snr_handle *h, void *gaps, u32 n)
{
	return 0;
}

/* ---- the handle ---- */

/* the values are the stock driver's, read from its handle setup, where this file says nothing else */
static int fill_handle(struct snr_handle *h)
{
	struct imx415 *s = of(h);
	int i;

	if (!s)
		return -1;
	strlcpy(h->model, "IMX415_MIPI", sizeof(h->model));
	h->i2c_cfg = (struct snr_i2c_cfg){ .mode = I2C_NORMAL, .format = I2C_A16D8, .speed = 300000, .addr = 0x34 };
	/* the board: both lines asserted by 1 (power_on and power_off pass these values on); the ISP outside the sensor;
	 * 10-bit raw on MIPI */
	h->reset_pol = 1;
	h->pwdn_pol = 1;
	h->vsync_pol = 0;
	h->hsync_pol = 0;
	h->pclk_pol = 0;
	h->isp_type = 1;
	h->bayer = 3;
	h->rgbir = 0;
	h->bus = MIPI_BUS;
	h->precision = modes[0].precision;
	h->conversion = 4;
	h->orient = ORIENT_NORMAL;
	h->mipi_format = 1;
	h->mclk = MCLK_27M;
	h->min_gain = GAIN_MIN;
	/* the AE's shutter and gain take effect two frames after their write */
	h->gain_delay = h->shutter_delay = 2;
	h->gain_ctrls = h->shutter_ctrls = 1;

	BUILD_BUG_ON(ARRAY_SIZE(modes) > ARRAY_SIZE(h->res));
	h->n_res = ARRAY_SIZE(modes);
	for (i = 0; i < ARRAY_SIZE(modes); i++) {
		const struct mode *m = &modes[i];

		h->res[i] = (struct snr_res){ .width = m->width, .height = m->height, .max_fps = m->max_fps,
					      .min_fps = MIN_FPS, .crop_x = CROP, .crop_y = CROP,
					      .out_width = m->out_width, .out_height = m->out_height };
		strlcpy(h->res[i].name, m->name, sizeof(h->res[i].name));
	}

	h->power_on = power_on;
	h->power_off = power_off;
	h->init = init;
	h->release = nothing;
	h->test_pattern = no_pattern;
	h->get_id = get_id;
	h->res_count = res_count;
	h->get_res = get_res;
	h->get_cur_res = get_cur_res;
	h->set_res = set_res;
	h->get_orient = get_orient;
	h->set_orient = set_orient;
	h->frame_notify = frame_notify;
	h->get_shutter = get_shutter;
	h->set_shutter = set_shutter;
	h->get_gain = get_gain;
	h->set_gain = set_gain;
	h->shutter_range = shutter_range;
	h->gain_range = gain_range;
	h->get_fps = get_fps;
	h->set_fps = set_fps;
	h->gain_linearity = no_linearity;
	h->shutter_info = shutter_info;

	*s = (struct imx415){ .want = { .gain = NO_GAIN } };
	use_mode(h, 0);
	s->sent = s->want;
	return 0;
}

static int __init imx415_load(void)
{
	int pad;

	/* the interface versions this driver is built for */
	if (DrvSensorHandleVer(2, 2) == -1 || DrvSensorIFVer(2, 1) == -1 || DrvSensorI2CVer(1, 1) == -1)
		return -EINVAL;
	for (pad = 0; pad < ARRAY_SIZE(pads); pad++) {
		if (!(chmap & BIT(pad)))
			continue;
		pads[pad] = CamOsMemAlloc(sizeof(*pads[pad]));
		if (!pads[pad])
			return -ENOMEM;
		*pads[pad] = (struct imx415){};
		DrvRegisterSensorDriverEx(pad, fill_handle, pads[pad]);
		DrvRegisterSensorI2CSlaveID(pad, i2c_slave_id >> (8 * pad) & 0xff);
	}
	return 0;
}

static void __exit imx415_unload(void)
{
	int pad;

	for (pad = 0; pad < ARRAY_SIZE(pads); pad++)
		if (pads[pad]) {
			DrvSensorRelease(pad);
			CamOsMemRelease(pads[pad]);
		}
}

module_init(imx415_load);
module_exit(imx415_unload);
MODULE_LICENSE("Dual MIT/GPL");
MODULE_DESCRIPTION("IMX415 sensor driver of the YIZHAN XHU4003 camera (SigmaStar SSC8836 / Mercury6)");
