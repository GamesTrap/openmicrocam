# OpenMicroCam hook for the YIZHAN XHU4003: the USB network of a camera whose stock firmware has none. The last line of
# /customer/set.sh sources it; the stock boot script (rcS) sources set.sh just before it starts the vendor app. Both files
# it changes are copies in /customer/microcam, bind-mounted over the vendor's, which stay as they are on the flash:
#   /config/modules/4.9.227/g_webcam.ko      ours, built from the camera's own: the same descriptors, and the RNDIS function
#   /customer/lib/plugins/libmain_uvc.so     the vendor app's USB plugin, loading the gadget with rndis_function_enable=1
# A copy is used only when both it and the vendor's file have the checksums it was made for. Then: /dev/pts (telnetd needs
# it; the stock boot mounts it only at a console login) and a loop that sets usb0 to 192.168.1.100 and starts telnetd.
# Settings: /customer/microcam/hook.conf (MICROCAM_NET=1 on, 0 off). What it did: /tmp/microcam-hook.log.
# Off for one boot: a file MICROCAM-STOCK in the SD card's root. Three boots in a row without a USB network 100 s after
# start set MICROCAM_NET to 0 (the camera is then the stock one). Removed for good: delete the hook's line from set.sh.
# Written after camera/imx678/hook.sh of the IMX678 fork of OpenMicroCam (github.com/Scalee/openmicrocam).
MC=/customer/microcam
MICROCAM_NET=1
[ -f $MC/hook.conf ] && . $MC/hook.conf
if [ -e /dev/mmcblk0 ]; then
  for mc_i in 1 2 3 4 5 6 7 8 9 10; do grep -q ' /mnt ' /proc/mounts && break; usleep 200000; done
  [ -f /mnt/MICROCAM-STOCK ] && MICROCAM_NET=0
fi
echo "microcam: NET=$MICROCAM_NET" > /tmp/microcam-hook.log

mc_same() { [ -f "$1" ] && [ "$(md5sum "$1" | cut -c1-32)" = "$2" ]; }

if [ "$MICROCAM_NET" = 1 ]; then
  mc_n=$(cat $MC/starts 2>/dev/null)
  case "$mc_n" in [0-9]) ;; *) mc_n=0 ;; esac
  mc_ours=$(sed -n 's/^\([0-9a-f]*\)  g_webcam.ko$/\1/p' $MC/md5.txt 2>/dev/null)
  if [ "$mc_n" -ge 3 ]; then
    echo "microcam: off: three boots without a USB network" >> /tmp/microcam-hook.log
    sed -i 's/^MICROCAM_NET=.*/MICROCAM_NET=0/' $MC/hook.conf; rm -f $MC/starts; sync; MICROCAM_NET=0
  elif [ -z "$mc_ours" ] || ! mc_same /config/modules/4.9.227/g_webcam.ko 773bc195d5cfe8741e61b9f56529446b ||
       ! mc_same $MC/g_webcam.ko "$mc_ours" ||
       ! mc_same /customer/lib/plugins/libmain_uvc.so 8ec5569909e65decec54a86005d44eb0 ||
       ! mc_same $MC/libmain_uvc.so b6e6aeeba2c2ee2296b527f91fb3843b; then
    echo "microcam: skipped: a checksum differs" >> /tmp/microcam-hook.log; MICROCAM_NET=0
  else
    echo $((mc_n + 1)) > $MC/starts; sync
    mount -o bind $MC/g_webcam.ko /config/modules/4.9.227/g_webcam.ko &&
      mount -o bind $MC/libmain_uvc.so /customer/lib/plugins/libmain_uvc.so &&
      echo "microcam: our gadget, RNDIS on" >> /tmp/microcam-hook.log || MICROCAM_NET=0
  fi
fi

if [ "$MICROCAM_NET" = 1 ]; then
  # the vendor's USB driver drops frames larger than one USB packet, hence MTU 400 (the computer's side as well)
  grep -q ' /dev/pts ' /proc/mounts || { mkdir -p /dev/pts; mount -t devpts devpts /dev/pts; }
  ( while true; do
      if ifconfig usb0 >/dev/null 2>&1 && ! ifconfig usb0 | grep -q 'inet addr:192.168.1.100'; then
        ifconfig usb0 192.168.1.100 netmask 255.255.255.0 mtu 400 up
      fi
      pidof telnetd >/dev/null || telnetd
      sleep 2
    done ) &
  # the network is proven when the gadget is loaded and usb0 has its address 100 s on; else the camera boots again
  ( sleep 100
    if lsmod | grep -q '^g_webcam' && ifconfig usb0 2>/dev/null | grep -q 'inet addr:192.168.1.100'; then
      rm -f $MC/starts; sync; echo "microcam: the USB network is up" >> /tmp/microcam-hook.log
    else
      echo "microcam: no USB network after 100 s, reboot" >> /tmp/microcam-hook.log; sync; reboot
    fi ) &
fi
