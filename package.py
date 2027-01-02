#!/usr/bin/env python3
"""The converter as one file for others: package.py [windows] [linux] [android] [--hooks]     (all without a name; into out/app/)

Windows: an .exe with everything inside, which unpacks itself at its first start. Linux: an AppImage; its window is built in an Ubuntu 22.04 container, so that
older systems can start it. Android: an app with the same window (app/android/); needs the SDK in ~/Android/Sdk with NDK 28 and a JDK. Needs mingw (x86_64-w64-mingw32), podman, and Rust in the game's .super3dx/carconv/rust (docs/NOTES.md). --hooks: the window can be driven by
app/drive.sh; files of their own, only for tests."""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from names import GAME  # noqa: E402
TOOLS, OUT, APP = os.path.join(GAME, ".super3dx", "carconv"), os.path.join(HERE, "out", "app"), os.path.join(HERE, "app")
NAME = "Fura3DXPlus-CarConverter"
MODULES = "app convert acdata basecars dials kn5 names reduce repack runner sound".split()
PYTHON = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18+20261215-x86_64-%s-install_only_stripped.tar.gz"
VGM = "https://github.com/vgmstream/vgmstream/releases/download/r2168/%s"
CHAQUO = "https://repo.maven.apache.org/maven2/com/chaquo/python/target/3.13.16-0/%s"
GET = {  # (NumPy and Pillow: from PyPI by name)
    "windows": [
        (PYTHON % "pc-windows-msvc", "8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932"),
        ("numpy-2.6.0-cp313-cp313-win_amd64.whl", "7fb5108428ca11eee17d8323ffaa75a9e3b27dcf5a24d59195eaecbbc7a7a6a3"),
        ("pillow-13.0.0-cp313-cp313-win_amd64.whl", "9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42"),
        (VGM % "vgmstream-win64.zip", "692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229"),
    ],
    "linux": [
        (PYTHON % "unknown-linux-gnu", "ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7"),
        ("numpy-2.6.0-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl", "f70aa880e06c55d07ad9b0575a524204309cbe16e19daf37c15e064e397f4e78"),
        ("pillow-13.0.0-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl", "5f56499c1a74d2b862beb0c33b8016f99d095858455df9d21583bbbc1c15b582"),
        (VGM % "vgmstream-linux.zip", "2dfdfddda68e0e36e62f20dc050a4e45f4bc3318c7efeadf8a063df646d57c84"),
    ],
    "android": [
        (CHAQUO % "target-3.13.16-0-stdlib.zip", "68e3f71e6e2f2a2febb22f2d3575657787b3dd94f07d2c6f3780461babbcbf58"),
        ("numpy-2.6.0-cp313-cp313-android_24_arm64_v8a.whl", "5338a9683a3efcfaec6255298b47e6c10d4fa46206cd8550732416601634c4d3"),
        ("https://chaquo.com/pypi-13.1/pillow/pillow-11.0.0-0-cp313-cp313-android_24_arm64_v8a.whl", "0d380685ae11d55ab6ac8152b1eb79999913c458f412fa50d7cc9157558bd174"),
        ("https://github.com/vgmstream/vgmstream/archive/refs/tags/r2168.tar.gz", "6390ac616c4a248616f1b9bf6352fe949fcf2350a84844ba9416feac94f02225"),
        (CHAQUO % "target-3.13.16-0-arm64-v8a.zip", "fae8cfd4d3910b6f978b22279fe820c0c6ba49d0ea20f7b106aa6130f1c8f355"),
        ("https://download.savannah.gnu.org/releases/freetype/freetype-2.14.3.tar.xz", "36bc4f1cc413335368ee656c42afca65c5a3987e8768cc28cf11ba775e785a5f"),
        ("https://chaquo.com/pypi-13.1/chaquopy-libjpeg/chaquopy_libjpeg-1.5.3-1-py3-none-android_21_arm64_v8a.whl", "5555be57a2633fb5a3c0c810e89c8b705c471e3dabd95aa596fc7fdd48322728"),
        ("https://chaquo.com/pypi-13.1/chaquopy-libpng/chaquopy_libpng-1.6.34-1-py3-none-android_21_arm64_v8a.whl", "e85448712d56821f5f4aa6909d1a79d2323e6c2038032fe4581dad3739afb551"),
    ],
}
APPIMAGE = [
    ("https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage", "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"),
    ("https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64", "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"),
]
# what Python brings that the converter never uses (paths in its library folder)
SPARE = """test idlelib tkinter turtledemo turtle.py ensurepip lib2to3 pydoc_data venv _pyrepl config-* site-packages/pip site-packages/pip-* site-packages/README.txt
    site-packages/numpy/*/tests site-packages/numpy/tests site-packages/numpy/f2py site-packages/numpy/_core/include site-packages/numpy/_core/lib site-packages/numpy/random/lib
    site-packages/PIL/_avif* lib-dynload/_test* lib-dynload/_tkinter* lib-dynload/_ctypes_test*""".split()


def run(cmd, **how):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **how)
    if p.returncode:
        sys.exit("%s\n%s" % (" ".join(cmd), p.stdout[-4000:]))
    return p.stdout


def fetch(url, sha):
    """a download with the checksum it has to have"""
    path = os.path.join(TOOLS, "dl", os.path.basename(url))
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if "/" not in url:
            project, version = url.split("-")[:2]
            with urllib.request.urlopen("https://pypi.org/pypi/%s/%s/json" % (project, version)) as r:
                url = next(f["url"] for f in json.load(r)["urls"] if f["filename"] == url)
        with urllib.request.urlopen(url) as r, open(path + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(path + ".part", path)
    with open(path, "rb") as f:
        got = hashlib.file_digest(f, "sha256").hexdigest()
    if got != sha:
        sys.exit("%s is not the file it was (sha256 %s)" % (path, got))
    return path


def drop(folder, names):
    for n in names:
        for p in glob.glob(os.path.join(folder, n)):
            (shutil.rmtree if os.path.isdir(p) and not os.path.islink(p) else os.remove)(p)


def put(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)


def tree(system, d):
    """python/, converter/ and licences/ as they lie beside the window"""
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    py, numpy, pillow, vgm, *more = (fetch(*g) for g in GET[system])
    lib = os.path.join(d, "python", "Lib" if system == "windows" else "lib/python3.13")
    if system == "android":
        with zipfile.ZipFile(py) as z:
            z.extractall(lib)
        phone_parts(d, lib, vgm, *more)
    else:
        with tarfile.open(py) as t:
            t.extractall(d, filter="tar")
    for wheel in (numpy, pillow):
        with zipfile.ZipFile(wheel) as z:
            z.extractall(os.path.join(lib, "site-packages"))
    drop(lib, SPARE + ["**/__pycache__"])
    if system == "android":
        shutil.rmtree(lib + "/site-packages/chaquopy", ignore_errors=True)
    elif system == "windows":
        drop(d + "/python", ["include", "libs", "tcl", "Scripts", "pythonw.exe", "DLLs/_test*", "DLLs/_ctypes_test*", "DLLs/_tkinter*", "DLLs/tcl*", "DLLs/tk*"])
        drop(lib, ["site-packages/numpy/**/*.lib"])
    else:
        drop(d + "/python", ["include", "share", "lib/libpython*", "lib/libtcl*", "lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread*", "lib/pkgconfig", "bin/idle*", "bin/pip*", "bin/pydoc*", "bin/*config"])
    con = os.path.join(d, "converter")
    for m in MODULES:
        put(os.path.join(HERE, m + ".py"), os.path.join(con, m + ".py"))
    for m in ("pack", "scene", "tex", "igb"):
        put(os.path.join(GAME, "tools", "stage", m + ".py"), os.path.join(con, m + ".py"))
    fonts = os.path.join(GAME, "tools", "headline", "fonts")
    put(fonts + "/LibreFranklin[wght].ttf", con + "/LibreFranklin[wght].ttf")
    put(os.path.join(HERE, "fonts", "Saira.ttf"), con + "/fonts/Saira.ttf")
    os.makedirs(con + "/meshopt")
    if system == "windows":
        run(["x86_64-w64-mingw32-g++", "-O2", "-shared", "-static", "-s", '-DMESHOPTIMIZER_API=extern "C" __declspec(dllexport)', "-o", con + "/meshopt/simplify.dll", "allocator.cpp", "simplifier.cpp", "seen.cpp"], cwd=HERE + "/meshopt")  # (by name: a full path would be in it)
    if system == "android":
        shutil.move(d + "/lib/simplify.so", con + "/meshopt/simplify.so")
    else:
        with zipfile.ZipFile(vgm) as z:
            z.extractall(os.path.join(con, "vgmstream"))
    drop(con + "/vgmstream", ["README.md", "USAGE.md"])
    if system == "linux":
        os.chmod(con + "/vgmstream/vgmstream-cli", 0o755)
    # made ahead, as the AppImage cannot be written to; without this computer's folders in them
    own = os.path.join(TOOLS, "linux", "py", "python", "bin", "python3")
    run([own, "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", "-s", d, d])

    lic = os.path.join(d, "licences")
    put(os.path.join(GAME, "LICENSE"), lic + "/fura3dxplus.txt")
    put(os.path.join(HERE, "LICENSE"), lic + "/car-converter.txt")
    put(os.path.join(HERE, "meshopt", "LICENSE.md"), lic + "/meshoptimizer.txt")
    put(fonts + "/OFL-librefranklin.txt", lic + "/libre-franklin.txt")
    put(next(iter(glob.glob(os.path.join(HERE, "fonts", "OFL*")))), lic + "/saira.txt")
    put({"windows": d + "/python/LICENSE.txt", "linux": lib + "/LICENSE.txt", "android": OUT + "/build/licences-python.txt"}[system], lic + "/python.txt")
    for f in glob.glob(lib + "/site-packages/*.dist-info/**/LICENSE*", recursive=True):
        put(f, "%s/%s" % (lic, re.sub(r"[/\\]", "-", os.path.relpath(f, lib + "/site-packages").replace(".dist-info", "").replace("licenses/", ""))) + ("" if f.endswith(".txt") else ".txt"))
    with zipfile.ZipFile(fetch(*GET["windows"][3])) as z, open(lic + "/vgmstream.txt", "wb") as f:
        f.write(z.read("COPYING"))
    put(os.path.join(APP, "README.txt"), os.path.join(d, "README.txt"))


def phone_parts(d, lib, vgm, target, freetype, *wheels):
    """lib/: what Android wants in the app's library folder (it starts programs from nowhere else); app/android/native.sh builds the rest"""
    os.makedirs(lib + "/lib-dynload")
    os.makedirs(d + "/lib")
    with zipfile.ZipFile(target) as z:
        for n in z.namelist():
            if n.endswith(".so") and not any(w in n for w in ("sqlite", "ssl", "_chaquopy", "libpython3.so")):
                with open((lib + "/lib-dynload/" if "lib-dynload" in n else d + "/lib/") + os.path.basename(n), "wb") as f:
                    f.write(z.read(n))
    for w in wheels:
        with zipfile.ZipFile(w) as z:
            for n in z.namelist():
                if n.endswith(".so"):
                    with open(d + "/lib/" + os.path.basename(n), "wb") as f:
                        f.write(z.read(n))
    src = OUT + "/build/sources"
    shutil.rmtree(src, ignore_errors=True)
    for a in (vgm, freetype):
        with tarfile.open(a) as t:
            t.extractall(src, filter="data")
    ft = glob.glob(src + "/freetype-*")[0]
    sys.path.insert(0, GAME + "/platform/android")
    import build_apk
    build_apk.vorbis()  # (libogg and libvorbis: the game's build has them too, and gets them the first time)
    run([APP + "/android/native.sh", d + "/lib", glob.glob(src + "/vgmstream-*")[0], ft, GAME + "/.super3dx/xiph"])
    put(ft + "/docs/FTL.TXT", d + "/licences/freetype.txt")
    with tarfile.open(fetch(*GET["linux"][0])) as t, open(OUT + "/build/licences-python.txt", "wb") as f:  # (the same Python; Android's comes without the text)
        f.write(t.extractfile("python/lib/python3.13/LICENSE.txt").read())


def cargo_env(**more):
    return {**os.environ, "RUSTUP_HOME": TOOLS + "/rust/rustup", "CARGO_HOME": TOOLS + "/rust/cargo", "PATH": TOOLS + "/rust/cargo/bin:" + os.environ["PATH"], **more}


def rust_licences(target, to):
    """the texts that come with the libraries in the window"""
    meta = json.loads(subprocess.run(["cargo", "metadata", "--format-version", "1", "--filter-platform", target, "--all-features"], cwd=APP, env=cargo_env(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout)
    seen = {}
    for p in sorted(meta["packages"], key=lambda p: p["name"]):
        for f in sorted(glob.glob(os.path.join(glob.escape(os.path.dirname(p["manifest_path"])), "LICEN[SC]E*")) + glob.glob(os.path.join(glob.escape(os.path.dirname(p["manifest_path"])), "COPYING*"))):
            if os.path.isfile(f):
                with open(f, encoding="utf-8", errors="replace") as t:
                    seen.setdefault(t.read().strip(), []).append("%s %s" % (p["name"], p["version"]))
        if not p["name"].startswith("fura") and not any(p["name"] + " " + p["version"] in v for v in seen.values()):
            seen.setdefault("Licence: %s (its text is not in the library)" % p["license"], []).append("%s %s" % (p["name"], p["version"]))
    with open(to, "w", encoding="utf-8") as f:
        f.write(("\n\n" + "=" * 100 + "\n\n").join(", ".join(who) + "\n\n" + text for text, who in seen.items()) + "\n")


def icon():
    """drawn here: the window's title bar as a square"""
    import names
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    im = Image.new("RGBA", (512, 512))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((16, 16, 496, 496), 84, (20, 20, 20, 255))
    for y in range(40, 480, 9):
        d.line((20, y, 492, y), (34, 34, 34, 255), 3)
    font = ImageFont.truetype(names.FONT, 236)
    font.set_variation_by_axes([850])
    glow = Image.new("RGBA", im.size)
    ImageDraw.Draw(glow).text((256, 214), "F3", (255, 26, 26, 255), font, "mm", stroke_width=12)
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(12)))
    d.text((256, 214), "F3", "white", font, "mm")
    d.rounded_rectangle((70, 360, 442, 432), 20, (226, 102, 15, 255), (255, 210, 174, 255), 5)
    font = ImageFont.truetype(names.FONT, 54)
    font.set_variation_by_axes([700])
    d.text((256, 397), "CARS", "white", font, "mm")
    os.makedirs(OUT + "/build", exist_ok=True)
    im.resize((256, 256), Image.LANCZOS).save(OUT + "/build/icon.png")
    im.save(OUT + "/build/icon.ico", sizes=[(s, s) for s in (16, 32, 48, 64, 128, 256)])


REMAP = "--remap-path-prefix=%s=cargo --remap-path-prefix=%s=. --remap-path-prefix=%s=home" % (TOOLS, HERE, os.path.expanduser("~"))


def features(hooks, *more):
    f = list(more) + (["hooks"] if hooks else [])
    return ["--features", ",".join(f)] if f else []


def windows(hooks):
    d, target = OUT + "/build/windows", "x86_64-pc-windows-gnu"
    tree("windows", d)
    rust_licences(target, d + "/licences/window.txt")
    payload, ident = pack(d)
    with open(OUT + "/build/icon.rc", "w") as f:
        f.write('1 ICON "icon.ico"\n')
    run(["x86_64-w64-mingw32-windres", "icon.rc", "-O", "coff", "-o", "icon.o"], cwd=OUT + "/build")
    flags = "-C link-arg=%s/build/icon.o " % OUT + REMAP
    env = cargo_env(FURA_PAYLOAD=payload, FURA_PAYLOAD_ID=ident, RUSTFLAGS=flags, CARGO_TARGET_DIR=OUT + "/build/target-windows")
    run(["cargo", "build", "--release", "--target", target] + features(hooks, "packed"), cwd=APP, env=env)
    out = "%s/%s%s.exe" % (OUT, NAME, "-test" if hooks else "")
    shutil.copyfile("%s/build/target-windows/%s/release/%s.exe" % (OUT, target, NAME), out)
    return out, d


def pack(d):
    """python/, converter/ and the rest as the zip the window carries; its path and a name for its folder"""
    payload = d + "-payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(glob.glob(d + "/**", recursive=True, include_hidden=True)):
            if os.path.isfile(p) and not p.startswith(d + "/lib/"):
                i = zipfile.ZipInfo(os.path.relpath(p, d).replace(os.sep, "/"))  # (no times: the same files give the same name for the folder they are unpacked into)
                i.compress_type = zipfile.ZIP_DEFLATED
                with open(p, "rb") as f:
                    z.writestr(i, f.read())
    with open(payload, "rb") as f:
        return payload, hashlib.file_digest(f, "sha256").hexdigest()[:12]


def linux(hooks):
    d = OUT + "/build/linux/AppDir"
    tree("linux", d)
    rust_licences("x86_64-unknown-linux-gnu", d + "/licences/window.txt")
    if subprocess.run(["podman", "image", "exists", "fura-carconv"]).returncode:
        run(["podman", "build", "-t", "fura-carconv", "-"], input="FROM docker.io/library/ubuntu:22.04\nRUN apt-get update && apt-get install -y --no-install-recommends g++ libc6-dev\n")
    # (the one beside reduce.py is this computer's own, which older systems cannot load)
    run(["podman", "run", "--rm", "-v", HERE + "/meshopt:/src:ro", "-v", d + "/converter/meshopt:/to", "fura-carconv", "sh", "-c",
         """g++ -O2 -shared -fPIC -static-libstdc++ -static-libgcc '-DMESHOPTIMIZER_API=extern "C"' -s -o /to/simplify.so /src/*.cpp"""])
    os.makedirs(OUT + "/build/target-linux", exist_ok=True)
    run(["podman", "run", "--rm", "-v", TOOLS + "/rust:/rust", "-v", APP + ":/app:ro", "-v", OUT + "/build/target-linux:/target", "-w", "/app", "-e", "RUSTUP_HOME=/rust/rustup", "-e", "CARGO_HOME=/rust/cargo",
         "-e", "CARGO_TARGET_DIR=/target", "fura-carconv", "/rust/cargo/bin/cargo", "build", "--release", "--locked"] + features(hooks))
    shutil.copy(OUT + "/build/target-linux/release/" + NAME, d + "/" + NAME)
    os.symlink(NAME, d + "/AppRun")
    put(OUT + "/build/icon.png", d + "/fura3dxplus-cars.png")
    os.symlink("fura3dxplus-cars.png", d + "/.DirIcon")
    with open(d + "/fura3dxplus-cars.desktop", "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Fura3DXPlus Car Converter\nComment=Assetto Corsa car mods into car packs for Fura3DXPlus\nExec=%s %%F\nIcon=fura3dxplus-cars\nCategories=Game;\nTerminal=false\n" % NAME)
    tool, runtime = (fetch(*a) for a in APPIMAGE)
    os.chmod(tool, 0o755)
    out = "%s/%s%s-x86_64.AppImage" % (OUT, NAME, "-test" if hooks else "")
    run([tool, "--appimage-extract-and-run", "--no-appstream", "--runtime-file", runtime, d, out], env={**os.environ, "ARCH": "x86_64"})
    return out, d


def android(hooks):
    d = OUT + "/build/android"
    tree("android", d)
    rust_licences("aarch64-linux-android", d + "/licences/window.txt")
    payload, ident = pack(d)
    sdk = os.path.expanduser("~/Android/Sdk")
    ndk = sorted(glob.glob(sdk + "/ndk/28.*/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang"))[-1]
    tools, jar = sdk + "/build-tools/36.0.0/", sdk + "/platforms/android-35/android.jar"
    env = cargo_env(FURA_PAYLOAD=payload, FURA_PAYLOAD_ID=ident, RUSTFLAGS=REMAP, CARGO_TARGET_DIR=OUT + "/build/target-android", CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER=ndk)
    run(["cargo", "build", "--release", "--locked", "--example", "carconv", "--target", "aarch64-linux-android"] + features(hooks, "packed"), cwd=APP, env=env)
    shutil.copyfile(OUT + "/build/target-android/aarch64-linux-android/release/examples/libcarconv.so", d + "/lib/libcarconv.so")
    w = OUT + "/build/apk"
    shutil.rmtree(w, ignore_errors=True)
    os.makedirs(w + "/res/mipmap-xxxhdpi")
    put(OUT + "/build/icon.png", w + "/res/mipmap-xxxhdpi/icon.png")
    run([tools + "aapt2", "compile", "--dir", w + "/res", "-o", w + "/res.zip"])
    run([tools + "aapt2", "link", "-o", w + "/base.apk", "-I", jar, "--manifest", APP + "/android/AndroidManifest.xml", "--min-sdk-version", "29", "--target-sdk-version", "35",
         "--version-code", "4", "--version-name", "1.0.3", w + "/res.zip"])
    run(["javac", "-source", "11", "-target", "11", "-nowarn", "-classpath", jar, "-d", w + "/classes"] + glob.glob(APP + "/android/java/**/*.java", recursive=True))
    run([tools + "d8", "--release", "--min-api", "29", "--lib", jar, "--output", w] + glob.glob(w + "/classes/**/*.class", recursive=True))
    with zipfile.ZipFile(w + "/base.apk", "a", zipfile.ZIP_DEFLATED) as z:
        z.write(w + "/classes.dex", "classes.dex")
        for f in sorted(glob.glob(d + "/lib/*.so")):
            z.write(f, "lib/arm64-v8a/" + os.path.basename(f))
    run([tools + "zipalign", "-f", "4", w + "/base.apk", w + "/aligned.apk"])
    # (Android takes updates only with the same key: the public app's is kept outside git, with its password beside it. Without it, a key made here, for trying the app)
    key = os.path.expanduser("~/.android/fura3dxplus-cars-release.keystore")
    word = "file:%s.pass" % key
    if hooks or not os.path.isfile(key):
        key, word = TOOLS + "/test.keystore", "pass:fura-cars"
        print("android: signed with the test key, not for a release")
        if not os.path.isfile(key):
            run(["keytool", "-genkeypair", "-keystore", key, "-storepass", "fura-cars", "-alias", "cars", "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000", "-dname", "CN=Fura3DXPlus Cars"])
    out = "%s/%s%s.apk" % (OUT, NAME, "-test" if hooks else "")
    run([tools + "apksigner", "sign", "--ks", key, "--ks-pass", word, "--out", out, w + "/aligned.apk"])
    drop(OUT, [os.path.basename(out) + ".idsig"])
    return out, d


def main():
    hooks, which = "--hooks" in sys.argv, [a for a in sys.argv[1:] if a != "--hooks"] or ["windows", "linux", "android"]
    os.makedirs(OUT, exist_ok=True)
    icon()
    with ThreadPoolExecutor() as pool:
        made = list(pool.map(lambda w: {"windows": windows, "linux": linux, "android": android}[w](hooks), which))
    home = os.path.expanduser("~").encode()
    for out, d in made:
        run([sys.executable, os.path.join(GAME, "tools", "leftovers.py"), d])
        for f in [out] + glob.glob(d + "/**", recursive=True, include_hidden=True):  # (of any size: leftovers.py looks only into small ones)
            if os.path.isfile(f):
                with open(f, "rb") as b:
                    if home in b.read():
                        sys.exit("%s holds this computer's folders" % f)
        print("%s: %.1f MB (%.1f unpacked)" % (os.path.relpath(out, HERE), os.path.getsize(out) / 1e6, sum(os.path.getsize(f) for f in glob.glob(d + "/**", recursive=True, include_hidden=True) if os.path.isfile(f)) / 1e6))
    if not hooks:
        put(os.path.join(APP, "README.txt"), OUT + "/README.txt")


if __name__ == "__main__":
    main()
