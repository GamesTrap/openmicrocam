# OpenMicroCam hook for the YIZHAN XHU4003. The last line of /customer/set.sh sources it; the stock boot script (rcS) sources
# set.sh just before it starts the vendor app (`./customer/WS_H &`). Everything it changes is a copy in /customer/microcam,
# bind-mounted over the vendor's file, which stays as it is on the flash; a copy is used only when both it and the vendor's
# file have the checksums it was made for. Two switches, in /customer/microcam/hook.conf:
#  MICROCAM_NET=1   the USB network: usb0 192.168.1.100/24, MTU 400, and telnet (/dev/pts is mounted: the stock boot mounts it
#                   only at a console login). With the vendor app: our gadget (g_webcam.ko, the vendor's descriptors and the
#                   RNDIS function) in place of the stock one, and the vendor app's USB plugin (libmain_uvc.so) loading it
#                   with rndis_function_enable=1.
#  MICROCAM_RUN=1   microcamd in place of the vendor app: mcd/start.sh bind-mounted over /customer/WS_H, every file of mcd/
#                   checked against mcd/md5.txt; it loads its own gadget, as MICROCAM_NET says.
# Off for one boot: a file MICROCAM-STOCK in the SD card's root. Three boots in a row without a USB network 100 s after
# start set MICROCAM_NET to 0, three boots in a row that never reach a minute of microcamd set MICROCAM_RUN to 0. Removed for
# good: delete the hook's line from set.sh. What it did: /tmp/microcam-hook.log; when the network check fails and a card is
# in, MICROCAM/diag.txt on it; when microcamd fails, /customer/microcam/last-failure.txt.
# Written after camera/imx678/hook.sh of the IMX678 fork of OpenMicroCam (github.com/Scalee/openmicrocam).
MC=/customer/microcam
MICROCAM_NET=1
MICROCAM_RUN=0
[ -f $MC/hook.conf ] && . $MC/hook.conf
if [ -e /dev/mmcblk0 ]; then
  for mc_i in 1 2 3 4 5 6 7 8 9 10; do grep -q ' /mnt ' /proc/mounts && break; usleep 200000; done
  [ -f /mnt/MICROCAM-STOCK ] && MICROCAM_NET=0 && MICROCAM_RUN=0
fi
echo "microcam: NET=$MICROCAM_NET RUN=$MICROCAM_RUN" > /tmp/microcam-hook.log

mc_same() { [ -f "$1" ] && [ "$(md5sum "$1" | cut -c1-32)" = "$2" ]; }
mc_set() { sed -i "s/^$1=.*/$1=$2/" $MC/hook.conf; }

if [ "$MICROCAM_RUN" = 1 ]; then
  mc_r=$(cat $MC/mcd/starts 2>/dev/null)
  case "$mc_r" in [0-9]) ;; *) mc_r=0 ;; esac
  mc_ok=1
  if [ -f $MC/mcd/md5.txt ]; then
    while read mc_sum mc_name; do
      mc_same "$MC/mcd/$mc_name" "$mc_sum" || { mc_ok=0; echo "microcam: mcd/$mc_name differs" >> /tmp/microcam-hook.log; }
    done < $MC/mcd/md5.txt
  else
    mc_ok=0
  fi
  [ -x $MC/mcd/start.sh ] && [ -x $MC/mcd/microcamd ] || mc_ok=0
  if [ $mc_ok = 0 ]; then
    echo "microcam: microcamd skipped: a checksum differs or a file is not executable" >> /tmp/microcam-hook.log; MICROCAM_RUN=0
  elif [ $mc_r -ge 3 ]; then
    echo "microcam: microcamd off: three boots without a minute of it" >> /tmp/microcam-hook.log
    mc_set MICROCAM_RUN 0; rm -f $MC/mcd/starts; sync; MICROCAM_RUN=0
  else
    echo $((mc_r + 1)) > $MC/mcd/starts; sync
    echo "MICROCAM_NET=$MICROCAM_NET" > /tmp/microcam.env
    mount -o bind $MC/mcd/start.sh /customer/WS_H && echo "microcam: microcamd in place of the vendor app" >> /tmp/microcam-hook.log ||
      MICROCAM_RUN=0
  fi
fi

if [ "$MICROCAM_NET" = 1 ] && [ "$MICROCAM_RUN" != 1 ]; then
  mc_n=$(cat $MC/starts 2>/dev/null)
  case "$mc_n" in [0-9]) ;; *) mc_n=0 ;; esac
  mc_ours=$(sed -n 's/^\([0-9a-f]*\)  g_webcam.ko$/\1/p' $MC/md5.txt 2>/dev/null)
  if [ "$mc_n" -ge 3 ]; then
    echo "microcam: network off: three boots without a USB network" >> /tmp/microcam-hook.log
    mc_set MICROCAM_NET 0; rm -f $MC/starts; sync; MICROCAM_NET=0
  elif [ -z "$mc_ours" ] || ! mc_same /config/modules/4.9.227/g_webcam.ko 773bc195d5cfe8741e61b9f56529446b ||
       ! mc_same $MC/g_webcam.ko "$mc_ours" ||
       ! mc_same /customer/lib/plugins/libmain_uvc.so 8ec5569909e65decec54a86005d44eb0 ||
       ! mc_same $MC/libmain_uvc.so b6e6aeeba2c2ee2296b527f91fb3843b; then
    echo "microcam: network skipped: a checksum differs" >> /tmp/microcam-hook.log; MICROCAM_NET=0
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
  # the network is proven when the gadget is loaded and usb0 has its address 100 s on; else the camera boots again, with
  # microcamd off first (its fallback counts boots that reach a minute, which this reboot would never leave to count)
  # a card in the camera at boot makes the vendor app switch the port to its USB-disk mode (g_mass_storage): no webcam, no
  # network, and no failure to count
  ( sleep 100
    if lsmod | grep -q '^g_mass_storage'; then
      rm -f $MC/starts; sync; echo "microcam: USB-disk mode (a card is in): network check skipped" >> /tmp/microcam-hook.log
    elif lsmod | grep -q '^g_webcam' && ifconfig usb0 2>/dev/null | grep -q 'inet addr:192.168.1.100'; then
      rm -f $MC/starts; sync; echo "microcam: the USB network is up" >> /tmp/microcam-hook.log
    else
      echo "microcam: no USB network after 100 s, reboot" >> /tmp/microcam-hook.log
      # what it saw, onto the card when one is in (nothing is written to the flash for it)
      [ -d /mnt/MICROCAM ] && { cat /tmp/microcam-hook.log; echo '--- lsmod'; lsmod; echo '--- ifconfig -a'; ifconfig -a; echo '--- dmesg'; dmesg | tail -80; } > /mnt/MICROCAM/diag.txt 2>&1
      [ "$MICROCAM_RUN" = 1 ] && { mc_set MICROCAM_RUN 0
        { cat /tmp/microcam-hook.log; echo '--- dmesg'; dmesg | grep -v '^[0-9a-f]\{4\}: ' | tail -200; echo '--- microcamd.log'; tail -c 4000 /tmp/microcam/microcamd.log; } > $MC/last-failure.txt 2>&1; }
      sync; reboot
    fi ) &
fi
