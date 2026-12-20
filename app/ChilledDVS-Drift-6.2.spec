# -*- mode: python ; coding: utf-8 -*-
# EVO 6.2 app (2026-12-20 (6.2)): the 6.1 spec plus evo_menu2 (the new F7 pages, imported lazily by evo_drift).
# Zero config: the relay settings are built in (evo_app_builtin, 6.1's file), the driver name comes from AC EVO,
# "Sign in with Steam" stores the token. Roleplay on for everyone.
a = Analysis(
    ['..\\src\\evo_drift.py'],
    pathex=['..\\src'],
    binaries=[],
    datas=[],
    hiddenimports=['tkinter', 'tkinter.font', 'webbrowser', 'evo_rp_app', 'evo_rp', 'evo_world', 'evo_app_builtin', 'evo_menu2'],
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
    a.binaries,
    a.datas,
    [],
    name='ChilledDVS-Drift',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
