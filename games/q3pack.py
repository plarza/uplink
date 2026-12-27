"""Convert supplied Arena UI textures and project the animated MD3 title at pack time."""
from pathlib import Path
import sys
import numpy as np
from PIL import Image
import idworld
from idactors import Actor

ART = """3_cursor2 addbotframe back_0 back_1 fight_0 fight_1 font1_prop font1_prop_glo
font2_prop frame1_l frame1_r frame2_l gs_arrows_0 gs_arrows_l gs_arrows_r maps_select
maps_selected opponents_select opponents_selected player_models_ports""".split()


def banner(actor, phase):
    angle = np.deg2rad(180 + 5*np.sin(phase / 5))
    c, s = np.cos(angle), np.sin(angle)
    out = np.zeros((240,1280,3),np.float32)
    def sample(path,u,v):
        tex = images[path]
        return tex[(v*len(tex)).astype(int)%len(tex), (u*tex.shape[1]).astype(int)%tex.shape[1]]
    images = {name:np.asarray(idworld.picture(actor.files,idworld.texture(actor.files,path)),dtype=np.float32)[:,:,:3]
              for name,path in [('gold','models/mapobjects/banner/q3banner02'),('glint','models/mapobjects/banner/q3banner02x'),
                                ('fire','textures/sfx/firegorre2'),('bolt','textures/sfx/bolts')]}
    wave = .5+.5*np.sin(phase*np.pi*.4)
    for shader, parts in actor.parts.items():
        x,y,z,u,v = np.concatenate(parts).T
        d = 300+c*x-s*y
        px = 640-(s*x+c*y)*640/np.tan(np.deg2rad(30))/d
        py = 120-(z-32)*120/np.tan(np.deg2rad(19.6875/2))/d
        for tri in np.stack([px,py,1/d,u/d,v/d],1).reshape(-1,3,5):
            x0,y0 = np.maximum(np.floor(tri[:,:2].min(0)).astype(int),0)
            x1,y1 = np.minimum(np.ceil(tri[:,:2].max(0)).astype(int),[1280,240])
            if x1<=x0 or y1<=y0: continue
            a,b,h = tri[:,:2]
            mat = np.stack([b-a,h-a])
            if abs(np.linalg.det(mat)) < 1e-6: continue
            iy,ix = np.mgrid[y0:y1,x0:x1]
            p,q = ((np.stack([ix,iy],2)+.5-a) @ np.linalg.inv(mat)).transpose(2,0,1)
            inside = (p>=0)&(q>=0)&(p+q<=1)
            p,q = p[inside],q[inside]
            w,U,V = (np.stack([1-p-q,p,q],1)@tri[:,2:]).T
            U,V = U/w,V/w
            if '02' in shader:
                rgb = wave*(sample('gold',2*U+.33*phase,V)+sample('gold',3*U-.45*phase,V))+sample('glint',4*U+phase,V)
            else:
                rgb = sample('fire',.05*U+.4*phase,.1*V+.3*phase)+wave*sample('bolt',.2*U+9*phase,.2*V+9*phase)+sample('fire',5*U+.09*phase,5*V+.04*phase)
            out[iy[inside],ix[inside]] += rgb
    return Image.fromarray(out.clip(0,255).astype('uint8')).resize((640,120),Image.Resampling.LANCZOS)


def main(root):
    actor = Actor('q3')
    import q3feedback
    q3feedback.export(actor.files,root)
    from q3liquid import export
    export(actor.files,root/"files")
    actor.model('models/mapobjects/banner/banner5.md3')
    dest = root/'files/menu/0'
    dest.mkdir(parents=True,exist_ok=True)
    names = []
    def put(name, image):
        image.save(dest/(name+'.png'))
        names.append(name+'.png')
    paths = ['menu/art/'+n for n in ART]+['menu/tab/'+n for n in ('name','score','time','ping')]+['gfx/2d/bigchars','textures/sfx/logo512']
    for path in paths:
        put(path.split('/')[-1],idworld.picture(actor.files,idworld.texture(actor.files,path)))
    for line in Path(__file__).with_name('maps.tsv').read_text().splitlines():
        idx,game,name = line.split()[:3]
        if game != 'q3': continue
        key = idworld.texture(actor.files,'levelshots/'+name)
        if key: put('level'+idx,idworld.picture(actor.files,key))
    sheet = Image.new('RGB',(640*4,120*8))
    for i in range(32):
        sheet.paste(banner(actor,i*np.pi*10/32),(i%4*640,i//4*120))
    put('banner',sheet)
    for i in range(1,5):
        name = f'menu{i}.wav'
        (dest/name).write_bytes(idworld.read(actor.files,'sound/misc/'+name))
        names.append(name)
    (dest/'index.txt').write_text('\n'.join(names)+'\n')


if __name__=='__main__':
    main(Path(sys.argv[1]))
