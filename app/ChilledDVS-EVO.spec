# -*- mode: python ; coding: utf-8 -*-
# EVO 6.2 app (2026-12-20 (6.2)): the 6.1 spec plus evo_menu2 (the new F7 pages, imported lazily by evo_drift).
# Zero config: the relay settings are built in (evo_app_builtin, 6.1's file), the driver name comes from AC EVO,
# "Sign in with Steam" stores the token. Roleplay on for everyone.
a = Analysis(
    ['..\\src\\evo_drift.py'],
    pathex=['..\\src'],
    binaries=[],
    datas=[],
    hiddenimports=['tkinter', 'tkinter.font', 'webbrowser', 'evo_abuse', 'evo_appstart', 'evo_cards', 'evo_condition', 'evo_customers', 'evo_groups', 'evo_groups_app', 'evo_i18n', 'evo_i18n_es', 'evo_mapedit', 'evo_menu2', 'evo_missions', 'evo_nav', 'evo_nav_data', 'evo_newjobs', 'evo_pad', 'evo_passengers', 'evo_phone', 'evo_property', 'evo_report', 'evo_ring', 'evo_ring_app', 'evo_routes', 'evo_rp', 'evo_rp_app', 'evo_social', 'evo_social_app', 'evo_speedrules', 'evo_stars', 'evo_stars_app', 'evo_stops', 'evo_stops_app', 'evo_story', 'evo_traps', 'evo_update', 'evo_voice', 'evo_where', 'evo_window', 'evo_world', 'evo_app_builtin'],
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
    name='ChilledDVS-EVO',
    icon='evo.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
