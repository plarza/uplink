"""Pose retail models on their attachment tags and render transparent selection portraits."""
import numpy as np
from PIL import Image
from q3motion import animations
from idworld import diffuse

def preview(a,name):
    a.parts.clear()
    base='models/players/'+name+'/'
    clips=animations(a.files,base)
    tag=None
    for part,clip,joint in [('lower','LEGS_IDLE','tag_torso'),('upper','TORSO_STAND','tag_head'),('head',None,None)]:
        tags=a.model(base+part+'.md3',clips[clip][0] if clip else 0,a.skin(base+part+'_default.skin'),tag)
        if part=='upper':
            a.model('models/weapons2/machinegun/machinegun.md3',transform=tags['tag_weapon'])
        tag=tags.get(joint)
    out=np.zeros((608,512,4),dtype=np.uint8)
    zbuf=np.zeros(out.shape[:2])
    xyz=np.concatenate([p for group in a.parts.values() for p in group])[:,:3]
    low,high=xyz[:,2].min(),xyz[:,2].max()
    scale=560/(high-low)
    for key,parts in a.parts.items():
        if not key or 'nodraw' in key: continue
        tex=np.array(diffuse(a.files,key,a.shaders.get(key.split('.')[0],'' )).convert('RGBA'))
        x,y,z,u,v=np.concatenate(parts).T
        px=256-(.866*y+.5*x)*scale
        py=24+(high-z)*scale
        depth=128+.866*x-.5*y
        for tri in np.stack([px,py,depth,u,v],1).reshape(-1,3,5):
            x0,y0=np.maximum(np.floor(tri[:,:2].min(0)).astype(int),0)
            x1,y1=np.minimum(np.ceil(tri[:,:2].max(0)).astype(int),[512,608])
            if x1<=x0 or y1<=y0: continue
            p,q,r=tri[:,:2]
            mat=np.stack([q-p,r-p])
            if abs(np.linalg.det(mat))<1e-6: continue
            iy,ix=np.mgrid[y0:y1,x0:x1]
            s,t=((np.stack([ix,iy],2)+.5-p)@np.linalg.inv(mat)).transpose(2,0,1)
            inside=(s>=0)&(t>=0)&(s+t<=1)
            s,t=s[inside],t[inside]
            d,U,V=(np.stack([1-s-t,s,t],1)@tri[:,2:]).T
            i,j=iy[inside],ix[inside]
            color=tex[(V*len(tex)).astype(int)%len(tex),(U*tex.shape[1]).astype(int)%tex.shape[1]]
            visible=d>zbuf[i,j]
            i,j=i[visible],j[visible]
            zbuf[i,j]=d[visible]
            out[i,j,:3]=color[visible,:3]
            out[i,j,3]=255
    return Image.fromarray(out).resize((256,304),Image.Resampling.LANCZOS)
