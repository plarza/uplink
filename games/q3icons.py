"""World-space geometry for the small animated Arena status-bar views."""
from pathlib import Path
import sys
import numpy as np
from characters import Q3
from idactors import Actor
from items import write, surfaces

def bake(root):
    (root/'0').mkdir(parents=True,exist_ok=True)
    actor = Actor('q3')
    def emit(key,diameter):
        groups = surfaces(actor)
        points = np.concatenate([part[:,:3] for _,part in groups])
        scale = diameter / np.ptp(points,axis=0).max()
        for _,part in groups:
            part[:,:3] *= scale
        write(root,0,'item'+str(key),groups)
        actor.parts.clear()
    for i,model in enumerate(Q3,1):
        path = 'models/players/'+model+'/head'
        actor.model(path+'.md3',0,actor.skin(path+'_default.skin'))
        emit(128+i,56)
    for i,kind in enumerate('machinegun shotgun grenade rocket lightning railgun plasma bfg'.split(),2):
        actor.model('models/powerups/ammo/'+kind+'am.md3')
        emit(160+i,32)
    actor.model('models/powerups/armor/armor_yel.md3')
    emit(170,40)

if __name__=='__main__':
    bake(Path(sys.argv[1]))
