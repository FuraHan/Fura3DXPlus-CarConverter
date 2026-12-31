#!/bin/bash
# the converter's native parts for Android, arm64: native.sh <out folder> <vgmstream's sources> <FreeType's> <folder of libogg and libvorbis>
# pyrun: Python as a program of its own (libpython has none), which the window starts as it does on a PC; vgmstream-cli with libvorbis alone (what FMOD's banks
# use since 2012; no MPEG or CELT); FreeType: the ready-made one for Android is of 2018 and puts the letters of bold text on top of each other; simplify: meshoptimizer. The programs are called lib*.so, as Android only starts programs from the app's library folder.
set -e
OUT=$(realpath "$1") V=$(realpath "$2") F=$(realpath "$3") H=$(cd "$(dirname "$0")/../.." && pwd); X=$(realpath "$4")
CC=$(ls -d ~/Android/Sdk/ndk/28.*/toolchains/llvm/prebuilt/linux-x86_64/bin | tail -1)/aarch64-linux-android29-clang
W=$OUT/obj; mkdir -p "$W"
MAP=-ffile-prefix-map=$HOME=. # (no folder of this computer in them)
M="$F/src"
"$CC" $MAP -O2 -w -fPIC -shared -s -DFT2_BUILD_LIBRARY -DDLL_EXPORT -I"$F/include" -Wl,-soname,libfreetype.so -o "$OUT/libfreetype.so" \
  "$M"/base/{ftbase,ftbbox,ftbitmap,ftcid,ftfstype,ftgasp,ftglyph,ftgxval,ftinit,ftmm,ftotval,ftpatent,ftpfr,ftstroke,ftsynth,fttype1,ftwinfnt,ftbdf,ftsystem,ftdebug}.c \
  "$M"/{autofit/autofit,bdf/bdf,cache/ftcache,cff/cff,cid/type1cid,gzip/ftgzip,lzw/ftlzw,pcf/pcf,pfr/pfr,psaux/psaux,pshinter/pshinter,psnames/psnames,raster/raster,sdf/sdf,sfnt/sfnt,smooth/smooth,svg/svg,truetype/truetype,type1/type1,type42/type42,winfonts/winfnt}.c
# (all libraries it or a module needs, by name: then nothing depends on LD_LIBRARY_PATH)
"$CC" -O2 -fPIE -pie -s '-Wl,-rpath,$ORIGIN,--no-as-needed' -o "$OUT/libpyrun.so" -xc - -xnone "$OUT"/lib{python3.13,crypto_python,jpeg_chaquopy,png16,freetype}.so <<'C'
#include <stdlib.h>
#include <wchar.h>
int Py_BytesMain(int, char **);
void Py_SetPythonHome(const wchar_t *);
int main(int n, char **a) { /* (the window passes -E, so PYTHONHOME does not count) */
  static wchar_t home[1024];
  const char *h = getenv("FURA_PYTHON");
  if (h && mbstowcs(home, h, 1023) != (size_t)-1) Py_SetPythonHome(home);
  return Py_BytesMain(n, a);
}
C
"${CC/clang/clang++}" -O2 -shared -fPIC -static-libstdc++ -s '-DMESHOPTIMIZER_API=extern "C" __attribute__((visibility("default")))' -Wl,-z,max-page-size=16384 "$MAP" -o "$OUT/simplify.so" "$H"/meshopt/*.cpp
FLAGS="$MAP -O2 -w -std=gnu11 -DVGM_USE_VORBIS -DVAR_ARRAYS -DHAVE_ALLOCA_H -D_FILE_OFFSET_BITS=64 -I$V -I$V/src -I$V/ext_includes -I$X/libogg-1.3.5/include -I$X/libvorbis-1.3.7/include -I$X/libvorbis-1.3.7/lib"
{ find "$V/src" "$V/cli" -name "*.c" ! -name "vgmstream123.c" ! -name "api_example.c" ! -path "*/fb2k/*"; ls "$X"/libogg-1.3.5/src/*.c; ls "$X"/libvorbis-1.3.7/lib/*.c | grep -vE "/(psytune|tone|barkmel)\.c"; } > "$W/list"
export CC W FLAGS
xargs -P 8 -I{} sh -c 'f={}; o=$W/$(echo "$f" | md5sum | cut -c1-16).o; [ "$o" -nt "$f" ] || "$CC" $FLAGS -c "$f" -o "$o"' < "$W/list"
"$CC" -fPIE -pie -s -o "$OUT/libvgmstream.so" $(while read -r f; do echo "$W/$(echo "$f" | md5sum | cut -c1-16).o"; done < "$W/list") -lm
rm -r "$W"
