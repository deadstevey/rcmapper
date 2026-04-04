# build.spec — RC Controller Mapper
# Run: pyinstaller build.spec
# Output: dist/RCMapper.exe  (no console window)
#
# Key fix: vgamepad ships its own ViGEmClient.dll inside the Python package.
# We explicitly collect all vgamepad binaries so PyInstaller bundles them
# into the exe's temp directory, where vgamepad knows to find them.

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_data_files

block_cipher = None

# Collect vgamepad's bundled DLLs (ViGEmClient.dll lives inside the package)
vgamepad_binaries = collect_dynamic_libs('vgamepad')
vgamepad_datas    = collect_data_files('vgamepad')

a = Analysis(
    ['app.py'],
    pathex=[str(Path('.').resolve())],
    binaries=vgamepad_binaries,
    datas=[
        *vgamepad_datas,
        # Bundle any JSON profiles found in the project directory
        ('*.json', '.'),
    ],
    hiddenimports=[
        'pygame',
        'pygame.joystick',
        'vgamepad',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='RCMapper',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon='icon.ico',      # uncomment + add icon.ico for a custom icon
)
