# -*- mode: python ; coding: utf-8 -*-
#
# Build with:   pyinstaller --noconfirm --clean Kei_Audio_Downloader.spec
#
# Bundles the expressions folder, kei.ico, ffmpeg.exe / ffprobe.exe and deno.exe into dist\Kei_Audio_Downloader\_internal,
# so nothing needs copying by hand after a build.

import os

HERE = SPECPATH  # folder containing this spec file

datas = [
    (os.path.join(HERE, 'expressions', 'idle.png'), 'expressions'),  # default face (required)
    (os.path.join(HERE, 'kei.ico'), '.'),   # window / taskbar icon
    (os.path.join(HERE, 'ffmpeg', 'ffmpeg.exe'), 'ffmpeg'),
    (os.path.join(HERE, 'ffmpeg', 'ffprobe.exe'), 'ffmpeg'),
    # Deno: JavaScript runtime yt-dlp needs for YouTube (avoids HTTP 403)
    (os.path.join(HERE, 'deno', 'deno.exe'), 'deno'),
]

for src, _ in datas:
    if not os.path.isfile(src):
        raise SystemExit(f'Missing file needed for the build: {src}')

# The rest of Kei's expressions: every other .png/.gif in the "expressions" folder.
# Missing ones fall back to other faces / idle.png inside the app.
EXPR_DIR = os.path.join(HERE, 'expressions')
if os.path.isdir(EXPR_DIR):
    for name in sorted(os.listdir(EXPR_DIR)):
        if name.lower().endswith(('.png', '.gif')) and name.lower() != 'idle.png':
            datas.append((os.path.join(EXPR_DIR, name), 'expressions'))


# spotDL (Spotify support) and libraries that load data files at runtime.
# collect_all grabs their code, data files and hidden imports; any that
# aren't installed are simply skipped.
from PyInstaller.utils.hooks import collect_all
binaries, hiddenimports = [], []
for pkg in ('spotdl', 'ytmusicapi', 'pykakasi', 'spotipy', 'spotipyFree',
            'spotapi', 'syncedlyrics', 'soundcloud', 'yt_dlp', 'yt_dlp_ejs'):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    except Exception:
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden


a = Analysis(
    [os.path.join(HERE, 'downloader_gui.py')],
    pathex=[HERE],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Kei_Audio_Downloader',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(HERE, 'kei.ico'),       # .exe icon in Explorer
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    # never UPX-compress ffmpeg: it's already large and UPX can break it
    upx_exclude=['ffmpeg.exe', 'ffprobe.exe', 'deno.exe'],
    name='Kei_Audio_Downloader',
)
