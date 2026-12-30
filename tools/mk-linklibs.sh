#!/bin/sh
# Link-time copies of the camera's MI libraries. The originals (in the camera's dump) carry no DT_SONAME, so a linker
# would record their full laptop path as NEEDED; the copies get SONAME = file name. Only the linker reads these; the
# camera runs its own. usage: mk-linklibs.sh   (settings, docs/TOOLS.md «Settings»: MICROCAM_SYSROOT in, MICROCAM_LINK_LIBS out)
set -e
eval "$(python3 "$(dirname "$0")/hostconf.py" --sh)"
S=${MICROCAM_SYSROOT:?MICROCAM_SYSROOT=<dump dir with miservice/lib>}
D=${MICROCAM_LINK_LIBS:?MICROCAM_LINK_LIBS=<a directory for the link-time copies>}
mkdir -p "$D"
find_lib() { for d in miservice/lib rootfs/lib; do [ -f "$S/$d/$1" ] && { echo "$S/$d/$1"; return; }; done; echo "mk-linklibs: $1 is in neither miservice/lib nor rootfs/lib of $S" >&2; return 1; }
if [ -f "$S/nand.bin" ]; then
  # a camera with a NAND flash (the XHU4003): checkparts knows the NOR camera's files and offsets only. The libraries are of
  # another build; what a microcamd linked against them needs is the SDK revision of the tested camera's, which each MI library carries
  for l in mi_common mi_sys mi_sensor mi_vif mi_isp cus3a ispalgo mi_scl mi_venc mi_disp mi_hdmi mi_rgn mi_gfx mi_vdec mi_jpd; do   # libcam_os_wrapper has no stamp
    strings -a "$(find_lib lib$l.so)" | grep -q 'project_commit.7251436 sdk_commit.80327e1' || {
      echo "mk-linklibs: lib$l.so is not of SDK revision project_commit.7251436 sdk_commit.80327e1, the tested firmware's" >&2; exit 1; }
  done
else
  # a dump whose libraries or kernel differ from the tested camera's builds a microcamd that fails only on the camera
  python3 "$(dirname "$0")/install/checkparts.py" "$S" --for build --quiet >&2 || exit 1
fi
for l in mi_common cam_os_wrapper mi_sys mi_sensor mi_vif mi_isp cus3a ispalgo mi_scl mi_venc mi_disp mi_hdmi mi_rgn mi_gfx mi_vdec mi_jpd; do
  f=lib$l.so
  cp "$(find_lib $f)" "$D/$f"
  patchelf --set-soname "$f" "$D/$f"
done
ls "$D" | wc -l; echo "link libs in $D"
