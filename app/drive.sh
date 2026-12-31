#!/bin/bash
# the window by script, in a virtual screen of its own: drive.sh <list> <out folder>   (needs kwin_wayland and a debug build, or APP=)
# each line of the list is a window: name|WxH|steps (src/hooks.rs; shot=NAME becomes a .png in the out folder)|mod|mod...
# each has a home folder of its own, <out>/<name>/home, so nothing of this computer's is touched
H=$(cd "$(dirname "$0")" && pwd)
if [ -z "$INNER" ]; then
  export INNER=1 LIST=$(realpath "$1") OUT=$(realpath -m "$2") APP=${APP:-$H/target/debug/Fura3DXPlus-CarConverter}
  mkdir -p "$OUT"
  timeout ${T:-150} dbus-run-session kwin_wayland --virtual --no-lockscreen --width 1600 --height 1000 --socket cars-$$ ${X:+--xwayland} --exit-with-session "$H/drive.sh" > "$OUT/kwin.txt" 2>&1
  "$H/../.venv/bin/python" - "$OUT" <<P
import glob, os, sys
from PIL import Image
for f in sorted(glob.glob(sys.argv[1] + "/*/*.ppm")):
    Image.open(f).save(f[:-3] + "png"); os.remove(f); print(f[:-3] + "png")
P
  exit
fi
[ -z "$X" ] && unset DISPLAY  # (X=1: programs that need X, such as Wine)
while IFS='|' read -r name size steps mods; do
  [ -z "$name" ] && continue
  d=$OUT/$name; mkdir -p "$d/home"
  IFS='|' read -ra m <<< "$mods"
  (cd "$d" && HOME=$d/home XDG_CONFIG_HOME= XDG_CACHE_HOME= FURA_CARS_SIZE=$size FURA_CARS_DO=$(sed "s#shot=\([a-z0-9_-]*\)#shot=$d/\1.ppm#g" <<< "$steps") timeout ${T:-140} "$APP" "${m[@]}" 2> "$d/err.txt"; echo "$name: ended with $?" >> "$OUT/ended.txt") &
done < "$LIST"
wait
