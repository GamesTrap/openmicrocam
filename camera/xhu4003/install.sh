#!/bin/sh
# OpenMicroCam install for the YIZHAN XHU4003, from the SD card that tools/install/xhu4003.py builds. Runs once as PID 1 of
# the one-time boot the card's H161X.bin starts: checks that the camera has the firmware this was made for, makes the patched
# copy of the vendor app's USB plugin, installs our gadget (and microcamd, when the card has it) into /customer/microcam,
# adds one line to /customer/set.sh, logs to MICROCAM/install.log on the card and reboots. Nothing of the vendor's files is
# changed but that one line; the original set.sh is kept as /customer/microcam/set.sh.orig.
# Written after the install of the IMX678 fork of OpenMicroCam (github.com/Scalee/openmicrocam, camera/imx678/install.sh).
C=/mnt/MICROCAM
MC=/customer/microcam

same() { [ -f "$1" ] && [ "$(md5sum "$1" | cut -c1-32)" = "$2" ]; }

# mc_patch NAME: the patched copy of the file `# target` names, as $MC/NAME, from patches/NAME.patch (lines `offset hex`)
mc_patch() {
  p=$C/patches/$1.patch
  target=$(sed -n 's/^# target //p' $p); from=$(sed -n 's/^# from //p' $p); to=$(sed -n 's/^# to //p' $p)
  same "$target" "$from" || { echo "FAIL: $target is not the file the patch was made for"; return 1; }
  cp "$target" $MC/$1.part || return 1
  grep -v '^#' $p | while read off hex; do
    n=$((${#hex} / 2))
    printf "$(echo "$hex" | sed 's/\(..\)/\\x\1/g')" > /tmp/mc-bytes
    [ "$(wc -c < /tmp/mc-bytes)" -eq $n ] || { echo "FAIL: printf"; exit 1; }
    dd if=/tmp/mc-bytes of=$MC/$1.part bs=1 seek=$off count=$n conv=notrunc 2>/dev/null || exit 1
  done || return 1
  same $MC/$1.part "$to" || { echo "FAIL: patched $1 is not as expected"; rm -f $MC/$1.part; return 1; }
  mv $MC/$1.part $MC/$1 && echo "patched copy $MC/$1"
}

mc_install() {
  echo "=== OpenMicroCam install, uptime $(cut -d' ' -f1 /proc/uptime) s"
  # the card inert for the vendor's sd_version_recognition whatever U-Boot's fatwrite managed
  rm -f /mnt/sd_version.txt
  mount -t ubifs ubi0:customer /customer || { echo "FAIL: mount /customer"; return 1; }
  if ! grep -q /customer/microcam/hook.sh /customer/set.sh; then
    same /customer/set.sh d5edba794177cc343683fd4bd8c234de || {
      echo "FAIL: /customer/set.sh is not the stock one; nothing changed"; return 1; }
  fi
  mkdir -p $MC || { echo "FAIL: mkdir"; return 1; }
  mc_patch libmain_uvc.so || return 1
  cp $C/g_webcam.ko $MC/g_webcam.ko && cp $C/md5.txt $MC/md5.txt || { echo "FAIL: copy g_webcam.ko"; return 1; }
  [ "$(md5sum $MC/g_webcam.ko | cut -c1-32)" = "$(sed -n 's/^\([0-9a-f]*\)  g_webcam.ko$/\1/p' $MC/md5.txt)" ] || {
    echo "FAIL: g_webcam.ko copied wrong"; return 1; }
  # a network-only card has no mcd/: microcamd stays as it is (its hook.conf says the vendor app)
  if [ -d $C/mcd ]; then
    mkdir -p $MC/mcd && cp $C/mcd/* $MC/mcd/ && chmod 755 $MC/mcd/microcamd $MC/mcd/start.sh || { echo "FAIL: copy mcd"; return 1; }
    while read sum name; do
      same $MC/mcd/$name $sum || { echo "FAIL: mcd/$name copied wrong"; return 1; }
    done < $MC/mcd/md5.txt
    rm -f $MC/mcd/starts
  fi
  cp $C/hook.sh $MC/hook.sh && cp $C/hook.conf $MC/hook.conf || { echo "FAIL: copy hook.sh / hook.conf"; return 1; }
  rm -f $MC/starts
  [ -f $MC/set.sh.orig ] || cp /customer/set.sh $MC/set.sh.orig
  if grep -q /customer/microcam/hook.sh /customer/set.sh; then
    echo "set.sh already has the hook line"
  else
    printf '[ -f /customer/microcam/hook.sh ] && . /customer/microcam/hook.sh\n' >> /customer/set.sh
    echo "hook line added to set.sh"
  fi
  sync
  grep ^MICROCAM $MC/hook.conf
  echo OK
}

mc_install > $C/install.log 2>&1 || echo "install FAILED (reason above)" >> $C/install.log
sync
umount /customer 2>/dev/null
echo "rebooting, uptime $(cut -d' ' -f1 /proc/uptime) s" >> $C/install.log
sync
reboot -f
sleep 10
echo b > /proc/sysrq-trigger
while true; do sleep 60; done
