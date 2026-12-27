"""Compile the four game Metal programs from their canonical Blood source strings."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as folder:
    objects = []
    for file, symbol in [('render_shader','SOURCE'), ('sky','SKY_SOURCE'), ('texture_gpu','UTX_SHADER'),
                         ('hud','HUD_SOURCE'), ('fx_shader','FX_SHADER'), ('tfc_fx','TFC_FX_SHADER'), ('q3_shader','Q3_SHADER'),
                         ('et_compass','ET_HUD_SOURCE'), ('et_fx','ET_FX'), ('chat','CHAT_SOURCE')]:
        source = (root / 'client' / f'game_{file}.blood').read_text()
        shader = re.search(r'const '+symbol+r': str = r#"(.*?)"#',source,re.S)
        if not shader:
            raise ValueError(f'Missing Metal program {symbol}')
        path = Path(folder) / (file+'.metal')
        path.write_text(shader[1])
        obj = path.with_suffix('.air')
        subprocess.run(['xcrun','metal','-mmacosx-version-min=15.0','-c',path,'-o',obj],check=True)
        objects.append(obj)
        if symbol == 'FX_SHADER':
            cs = path.with_suffix('.cs.air')
            subprocess.run(['xcrun','metal','-DCS_ART=1','-mmacosx-version-min=15.0','-c',path,'-o',cs],check=True)
            objects.append(cs)
    subprocess.run(['xcrun','metallib',*objects,'-o',sys.argv[1]],check=True)
