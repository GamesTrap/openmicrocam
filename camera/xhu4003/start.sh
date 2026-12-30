#!/bin/sh
# OpenMicroCam's microcamd in place of the vendor app on the Yizhan XHU4003. hook.sh bind-mounts this file over
# /customer/WS_H when MICROCAM_RUN is 1, so the stock boot script's `./customer/WS_H &` starts it: our gadget (the RNDIS
# function as MICROCAM_NET says), our modules, our IMX415 driver in place of the stock one, then microcamd, restarted when it
# exits. The stock boot script has loaded the USB stack (udc-core … udc-msb250x) and the stock sensor driver by then.
# Fallback: three exits within a minute of their start set MICROCAM_RUN to 0 and reboot to the vendor app (hook.sh does the
# same after three boots that never reach a minute). Logs in RAM: /tmp/microcam-hook.log, /tmp/microcam/; a fallback saves them with the kernel's messages to /customer/microcam/last-failure.txt.
# Written after camera/imx678/start.sh of the IMX678 fork of OpenMicroCam (github.com/Scalee/openmicrocam) and camera/app-start.sh.
MC=/customer/microcam
M=$MC/mcd
L=/tmp/microcam
# the SD hotplug script signals `pidof WS_H` (this script) on card insert / removal: ignored here, reset for microcamd
trap '' USR1 USR2 HUP
mkdir -p $L
exec >> /tmp/microcam-hook.log 2>&1
export LD_LIBRARY_PATH=/lib:/config/lib
MICROCAM_NET=1
[ -f /tmp/microcam.env ] && . /tmp/microcam.env
up() { cut -d. -f1 /proc/uptime; }
fallback() {
  echo "microcam: $(up) s: microcamd: $1; MICROCAM_RUN=0, rebooting to the vendor app"
  sed -i 's/^MICROCAM_RUN=.*/MICROCAM_RUN=0/' $MC/hook.conf
  rm -f $M/starts
  { cat /tmp/microcam-hook.log; echo '--- dmesg'; dmesg | grep -v '^[0-9a-f]\{4\}: ' | tail -200; echo '--- microcamd.log'; tail -c 4000 /tmp/microcam/microcamd.log; } > $MC/last-failure.txt 2>&1   # the log is in RAM: the reason survives the reboot
  sync; sleep 1; reboot; exit 1
}
echo "microcam: $(up) s: microcamd start, NET=$MICROCAM_NET"

# the boot animation (started by /etc/init.sh) holds the display; the vendor app stops it as well
killall bootAnim 2>/dev/null
for i in 1 2 3 4 5; do pidof bootAnim >/dev/null || break; sleep 1; done

# UVC interfaces: RNDIS takes 0 and 1 when it is there
if [ "$MICROCAM_NET" = 1 ]; then VC=2; VS=3; else VC=0; VS=1; fi
sed -e "s/^vc_interface = .*/vc_interface = $VC/" -e "s/^vs_interface = .*/vs_interface = $VS/" $M/config.toml > $L/config.toml
cp $M/policy.toml $L/        # microcamd reads policy.toml beside its config

# fb0's driver is the vendor app's: microcamd draws HDMI's menu into its frames and never loads it; its reserve goes back to
# the media heap. Its window (U-Boot's logo) is hidden first: unloaded, fbdev leaves it on
[ -x $M/fbhide ] && $M/fbhide
rmmod fbdev
# the SD card is microcamd's: it mounts and unmounts it itself, so the vendor's mdev hook is made to do nothing
printf '#!/bin/sh\n' > $L/sd_hotplug.sh && chmod +x $L/sd_hotplug.sh && mount -o bind $L/sd_hotplug.sh /customer/sd_hotplug.sh

# the gadget (no mass-storage LUN: with the network and the video the USB controller has no endpoints left for it)
insmod $M/g_webcam.ko streaming_maxpacket=3072 uvc_function_enable=1 uac_function_enable=0 rndis_function_enable=$MICROCAM_NET ||
  fallback "the USB gadget did not load"
insmod $M/microcam_sys.ko || fallback "microcam_sys did not load"
insmod $M/microcam_canvas.ko || fallback "microcam_canvas did not load"
echo 480000000 > /sys/devices/virtual/mstar/mscl/clk
# kernel errors off the serial console (written synchronously at 115200 baud); they stay in dmesg
echo 3 > /proc/sys/kernel/printk
rmmod drv_ms_cus_imx415_MIPI || fallback "the stock sensor driver did not unload"
insmod $M/drv_ms_cus_imx415_MIPI.ko chmap=1 lane_num=4 || fallback "our sensor driver did not load"
echo "microcam: $(up) s: gadget, modules and sensor driver in place"

# microcamd's console output (in RAM; its own log is a fixed 1 MB ring): kept to its last 64 KB once past 256 KB
( while true; do
    sleep 600
    if [ "$(wc -c < $L/microcamd.log 2>/dev/null || echo 0)" -gt 262144 ]; then
      tail -c 65536 $L/microcamd.log > $L/trim.tmp && cat $L/trim.tmp > $L/microcamd.log; rm -f $L/trim.tmp
    fi
  done ) &

# the OSD menu, a client of microcamd's socket (it waits for it), started again whenever it ends: it ends itself when its loop
# hangs or microcamd speaks another protocol; the pause doubles up to 30 s while it keeps ending at once, and is back to 1 s
# after a run of a minute. Copied to RAM to be run: the flash copy needs no executable bit.
if cp $M/microcam-menu $L/microcam-menu && chmod +x $L/microcam-menu; then
  ( P=1; while :; do
      T=$(up); echo "menu start at $T s" >> /tmp/microcam-menu.log
      $L/microcam-menu /tmp/microcam.sock >> /tmp/microcam-menu.log 2>&1
      echo "menu ended: $?" >> /tmp/microcam-menu.log
      [ $(( $(up) - T )) -ge 60 ] && P=1
      sleep $P; [ $P -lt 30 ] && P=$((P * 2)); [ $P -gt 30 ] && P=30
    done ) </dev/null >/dev/null 2>&1 &
fi

quick=0
while true; do
  t0=$(up)
  : > $L/microcamd.log
  ( trap - USR1 USR2 HUP; exec $M/microcamd $L/config.toml ) >> $L/microcamd.log 2>&1 &
  pid=$!
  echo "microcam: $t0 s: microcamd pid $pid"
  # a minute up: this boot counts as good
  ( sleep 60; kill -0 $pid 2>/dev/null && rm -f $M/starts && sync ) &
  wait $pid
  rc=$?
  t=$(( $(up) - t0 ))
  echo "microcam: $(up) s: microcamd exited rc=$rc after $t s"
  cp $L/microcamd.log $L/microcamd.prev.log
  if [ $t -lt 60 ]; then
    quick=$((quick + 1))
    [ $quick -ge 3 ] && fallback "three exits within a minute"
  else
    quick=0
  fi
  sleep 2
done
