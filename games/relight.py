"""Repack the light atlas of a GoldSrc map for the picture coder.

The baker lays hundreds of unrelated rectangles edge to edge, so nearly every transform
block has a seam. Here each rectangle starts on a multiple of four texels, its border is
repeated into the gap, and rectangles of like height and brightness sit together. Light
coordinates move with their rectangle by whole texels, so sampling is unchanged.
"""
import numpy as np


def islands(uv, W, H):
    """Triangle corners in texels to disjoint texel boxes (inclusive), and the box of each triangle."""
    lo=np.floor(uv.min(1)-.5+.02).astype(int);hi=np.maximum(np.ceil(uv.max(1)-.5-.02).astype(int),lo)
    lo=np.clip(lo,0,[W-1,H-1]);hi=np.clip(hi,0,[W-1,H-1])
    own=np.full((H,W),-1);par=list(range(len(uv)))
    def f(i):
        while par[i]!=i:par[i]=par[par[i]];i=par[i]
        return i
    box={}
    for i in range(len(uv)):
        a=[*lo[i],*hi[i]];r=i
        while True:
            o=np.unique(own[a[1]:a[3]+1,a[0]:a[2]+1]);o={f(x) for x in o if x>=0}-{f(r)}
            if not o:break
            for x in o:
                b=box.pop(x);a=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])];par[x]=f(r)
        r=f(r)
        if r in box and box[r]!=a:b=box[r];a=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])]
        box[r]=a;own[a[1]:a[3]+1,a[0]:a[2]+1]=r
    return box,[f(i) for i in range(len(uv))]
def pack(img,box,step):
    k=sorted(box);up=lambda v:(v+step-1)//step*step
    R=[(box[i][2]-box[i][0]+1,box[i][3]-box[i][1]+1) for i in k];area=sum(up(w)*up(h) for w,h in R)
    W=1<<int(np.ceil(np.log2(max(np.sqrt(area),max(up(w) for w,_ in R)))))
    mean=[img[box[i][1]:box[i][3]+1,box[i][0]:box[i][2]+1].mean() for i in k]
    order=sorted(range(len(k)),key=lambda j:(-up(R[j][1]),mean[j]));x=y=row=0;at={}
    for j in order:
        w,h=map(up,R[j])
        if x+w>W:x=0;y+=row;row=0
        at[k[j]]=(x,y);row=max(row,h);x+=w
    H=up(y+row);H=(H+7)//8*8;out=np.zeros((H,W,3),'u1')
    for j,i in enumerate(k):
        a=box[i];w,h=map(up,R[j]);p=img[a[1]:a[3]+1,a[0]:a[2]+1];out[at[i][1]:at[i][1]+h,at[i][0]:at[i][0]+w]=np.pad(p,((0,h-p.shape[0]),(0,w-p.shape[1]),(0,0)),'edge')
    return out,at


def relight(mesh, rows, load):
    """Mesh bytes, light name of each material, name -> RGB. Returns new mesh bytes and {name: picture}."""
    v = np.frombuffer(mesh,'<f4').reshape(-1,8).copy()
    ids = v[:,7].copy().view('<u4')[::3]
    made = {}
    for name in sorted(set(rows)):
        old = load(name)
        if old.shape[0]*old.shape[1] < 4096: continue
        pick = np.isin(ids,[i for i, r in enumerate(rows) if r == name])
        if not pick.any(): continue
        h, w = old.shape[:2]
        uv = v[:,5:7].reshape(-1,3,2)[pick].astype(float)*[w,h]
        if uv.min() < 0 or (uv > [w,h]).any(): continue
        box, own = islands(uv,w,h)
        new, at = pack(old,box,4)
        shift = np.array([[at[i][0]-box[i][0],at[i][1]-box[i][1]] for i in own])
        moved = uv+shift[:,None]
        # Every corner must see the same light as before.
        a, b = sample(old,uv.reshape(-1,2)), sample(new,moved.reshape(-1,2))
        if np.abs(a-b).max() > 6: raise ValueError(f'light moved: {np.abs(a-b).max()}')
        far = v[:,5:7].reshape(-1,3,2); far[pick] = moved/[new.shape[1],new.shape[0]]
        v[:,5:7] = far.reshape(-1,2)
        made[name] = new
    return v.tobytes(), made


def sample(img, p):
    h, w = img.shape[:2]
    p = p-.5; i = np.floor(p).astype(int); f = p-i
    g = lambda dx, dy: img[np.clip(i[:,1]+dy,0,h-1),np.clip(i[:,0]+dx,0,w-1)].astype(float)
    x, y = f[:,:1], f[:,1:]
    return (g(0,0)*(1-x)+g(1,0)*x)*(1-y)+(g(0,1)*(1-x)+g(1,1)*x)*y
