# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis([str(root / 'packaging' / 'entry.py')],
             pathex=[str(root / 'src')], binaries=[],
             datas=[(str(root / 'LICENSE'), '.'),
                    (str(root / 'src' / 'anchorlab' / 'data' / '*.csv'), 'anchorlab/data')],
             hiddenimports=[],
             excludes=['scipy', 'pyqtgraph', 'pytest', 'tkinter', 'matplotlib', 'PIL'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='AnchorLab',
          debug=False, strip=False, upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='AnchorLab')
