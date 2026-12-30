//! The non-MI knobs the pipeline needs: the sensor driver's live frame rate and frame length, the sensor orientation through the
//! mi_sensor procfs, the scaler clock.

use std::fs;
use std::io;


/// A sensor driver of ours (the live parameters, the mode list) and the IQ file its camera's sensor takes.
pub struct Sensor {
    pub module: &'static str,
    pub iq_bin: &'static str,
}

/// The sensor drivers of ours: the camera's GC8613 (its IQ file installed with microcamd) and the XHU4003's IMX415 (the
/// camera's own, in /config/iqfile).
pub const SENSORS: [Sensor; 2] = [
    Sensor { module: "drv_ms_cus_gc8613_MIPI", iq_bin: "/customer/microcam/iq_file_gc8613.bin" },
    Sensor { module: "drv_ms_cus_imx415_MIPI", iq_bin: "/config/iqfile/iq_file_imx415.bin" },
];

/// The sensor driver that is loaded (the GC8613's when none is).
pub fn sensor() -> &'static Sensor {
    SENSORS.iter().find(|s| std::path::Path::new(&format!("/sys/module/{}", s.module)).exists()).unwrap_or(&SENSORS[0])
}

/// A parameter of the loaded sensor driver.
pub fn sensor_param(name: &str) -> String {
    format!("/sys/module/{}/parameters/{name}", sensor().module)
}

pub const SENSOR_PROC: &str = "/proc/mi_modules/mi_sensor/mi_sensor0";
pub const SCL_CLOCK: &str = "/sys/devices/virtual/mstar/mscl/clk";

/// Frame length from the next frame on: the driver computes lines_per_second / fps, never shorter than the mode's own
/// frame. 0 restores the mode's rate: written as a rate above every mode's, which the driver clamps to the mode's own
/// frame — its own 0 means «nothing pending» and would leave the last length (a 4K45 stream after 30-Hz idle ran at
/// 30, 2026-11-11). Only our driver has this parameter.
pub fn set_fps_live(fps: u32) -> io::Result<()> {
    let fps = if fps == 0 { 1000 } else { fps };
    fs::write(sensor_param("fps_live"), format!("{fps}\n"))
}

/// Frame length in lines from the next frame on (same mode and line time). Only our driver has this parameter.
pub fn set_frame_lines(lines: u32) -> io::Result<()> {
    fs::write(sensor_param("vts_live"), format!("{lines}\n"))
}

/// The frame length in lines in effect.
pub fn frame_lines() -> io::Result<u32> {
    let s = fs::read_to_string(sensor_param("ae_vts"))?;
    s.trim().parse().map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "ae_vts not a number"))
}

/// `setmirrorflip <pad> <mirror> <flip>` — the orientation the vendor app sets once after start (`0 1 1`); a
/// re-created sensor starts flipped unless it is repeated.
pub fn set_orientation(pad: u32, mirror: bool, flip: bool) -> io::Result<()> {
    fs::write(SENSOR_PROC, format!("setmirrorflip {pad} {} {}\n", mirror as u8, flip as u8))
}

pub fn set_scl_clock(hz: u32) -> io::Result<()> {
    fs::write(SCL_CLOCK, format!("{hz}\n"))
}

pub fn scl_clock() -> io::Result<u32> {
    let s = fs::read_to_string(SCL_CLOCK)?;
    s.trim().parse().map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "scl clock not a number"))
}
