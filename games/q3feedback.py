"""Pack the status type, medals, and one-shot Arena feedback samples."""
import idworld
from PIL import Image
from pathlib import Path

def export(files,root):
    out=root/'files/hud'
    out.mkdir(exist_ok=True,parents=True)
    sheet=Image.new('RGBA',(1024,512))
    sheet.paste(idworld.picture(files,'gfx/2d/bigchars.tga'),(0,0))
    for i,kind in enumerate(('excellent','impressive','gauntlet')):
        icon=idworld.picture(files,'menu/medals/medal_'+kind+'.tga')
        sheet.paste(icon.resize((48,48),Image.Resampling.LANCZOS),(256+48*i,0))
    for i,kind in enumerate(('score','ping','time','name')):
        sheet.paste(idworld.picture(files,'menu/tab/'+kind+'.tga').resize((64,32)),(256+64*i,64))
    sheet.paste(idworld.picture(files,'gfx/2d/lag.jpg').resize((48,48)),(512,64))
    sheet.paste(idworld.picture(files,'gfx/2d/net.jpg').convert('RGBA').resize((48,48)),(576,64))
    (out/'q3.rgba').write_bytes(sheet.convert('RGBa').tobytes())
    samples=[]
    for folder,stems in [('feedback','excellent impressive humiliation takenlead tiedlead lostlead'),
                         ('misc','am_pkup w_pkup ar1_pkup ar2_pkup'),
                         ('items','s_health n_health l_health m_health haste invisibility flight regeneration protect use_medkit wearoff'),
                         ('player/footsteps','step3 step4 splash1 splash2 splash3 splash4')]:
        for stem in stems.split():
            key='sound/'+folder+'/'+stem+'.wav'
            if key not in files: raise ValueError(key)
            dest=root/'sounds/q3'/key
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_bytes(idworld.read(files,key))
            samples.append(f'q3/{key[:-4]}\t-\t-\t{Path(files[key][0].filename).name}:{key}\n')
    (root/'sounds.tsv').write_text(''.join(samples))

if __name__=='__main__':
    import sys
    export(idworld.archives('q3',False)[0],Path(sys.argv[1]))
