# -*- mode: python ; coding: utf-8 -*-
#
# Build with:   pyinstaller --noconfirm --clean YT_audio_converter.spec
#
# Bundles kei.png and ffmpeg.exe / ffprobe.exe into dist\YT_audio_converter\_internal,
# so nothing needs copying by hand after a build.

import os

HERE = SPECPATH  # folder containing this spec file

datas = [
    (os.path.join(HERE, 'kei.png'), '.'),
    (os.path.join(HERE, 'ffmpeg', 'ffmpeg.exe'), 'ffmpeg'),
    (os.path.join(HERE, 'ffmpeg', 'ffprobe.exe'), 'ffmpeg'),
]

for src, _ in datas:
    if not os.path.isfile(src):
        raise SystemExit(f'Missing file needed for the build: {src}')


a = Analysis(
    [os.path.join(HERE, 'downloader_gui.py')],
    pathex=[HERE],
    binaries=[],
    datas=datas,
    hiddenimports=[],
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
    name='YT_audio_converter',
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
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    # never UPX-compress ffmpeg: it's already large and UPX can break it
    upx_exclude=['ffmpeg.exe', 'ffprobe.exe'],
    name='YT_audio_converter',
)
# -*- mode: python ; coding: utf-8 -*-
#
# Build with:   pyinstaller --noconfirm --clean YT_audio_converter.spec
#
# Bundles kei.png and ffmpeg.exe / ffprobe.exe into dist\YT_audio_converter\_internal,
# so nothing needs copying by hand after a build.

import os

HERE = SPECPATH  # folder containing this spec file

datas = [
    (os.path.join(HERE, 'kei.png'), '.'),
    (os.path.join(HERE, 'ffmpeg', 'ffmpeg.exe'), 'ffmpeg'),
    (os.path.join(HERE, 'ffmpeg', 'ffprobe.exe'), 'ffmpeg'),
]

for src, _ in datas:
    if not os.path.isfile(src):
        raise SystemExit(f'Missing file needed for the build: {src}')


a = Analysis(
    [os.path.join(HERE, 'downloader_gui.py')],
    pathex=[HERE],
    binaries=[],
    datas=datas,
    hiddenimports=[],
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
    name='YT_audio_converter',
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
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    # never UPX-compress ffmpeg: it's already large and UPX can break it
    upx_exclude=['ffmpeg.exe', 'ffprobe.exe'],
    name='YT_audio_converter',
)
