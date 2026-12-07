analysis = Analysis(
    ["dance.py"],
    datas=[("static", "static")],
    optimize=0,
)
pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="JoyDance",
    icon="assets/favicon.ico",
    upx=True,
    console=True,
)
