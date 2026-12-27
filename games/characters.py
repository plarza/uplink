"""Characters, held weapons, pickups, portraits and the shared HUD sheets, from the retail models.

characters.py OUT writes OUT/{actors,faces,hud,textures}.
"""
from pathlib import Path
from io import BytesIO
import sys

from PIL import Image
import goldactors
import hud
import idactors
import idworld
import items
import q3motion
import tfcactors

Q3 = 'sarge anarki biker bitterman bones crash doom grunt hunter keel klesk lucy major mynx orbb ranger razor slash sorlag tankjr uriel visor xaero'.split()
CS = 'terror urban leet gsg9 arctic sas guerilla gign'.split()
ET = 'soldier medic engineer fieldops covertops'.split()
TFC = 'scout sniper soldier demoman medic hwguy pyro spy engineer civilian'.split()


def portrait(source, out):
    with Image.open(source) as src:
        image = src.convert('RGBA')
        image.thumbnail((256,256),Image.Resampling.LANCZOS)
        image.save(out,optimize=True)


def main(root):
    source = idworld.ROOT
    actors = root/'actors'
    et = idworld.archives('et', False)[0]
    for game, names, icon in ((1,CS,lambda n:source/'cs16/cstrike/gfx/vgui'/f'{n}.tga'),
                              (2,ET,lambda n:BytesIO(idworld.read(et,f'gfx/limbo/ic_{n}.tga'))),
                              (3,TFC,lambda n:source/'tfc/tfc/gfx/vgui'/f'640_{n}blue.tga')):
        gallery = root/'faces'/str(game)
        gallery.mkdir(parents=True, exist_ok=True)
        for n, name in enumerate(names, 1): portrait(icon(name),gallery/f'{n}.png')
    for n, name in enumerate(Q3, 1): q3motion.bake(actors/f'0/player{n}','models/players/'+name+'/')
    idactors.guns(actors)
    goldactors.guns(root)
    items.main(actors)
    for number, model in ((17,'sentry1'),(26,'ngrenade'),(27,'detpack'),(28,'dispenser'),(29,'sentry2'),(30,'sentry3'),(31,'base'),(32,'teleporter'),(33,'teleporter')):
        items.write(actors,3,f'missile{number}',goldactors.load(3,model))
    # What you build yourself is blue.
    for number, model in ((40,'sentry1'),(41,'sentry2'),(42,'sentry3'),(43,'teleporter'),(44,'teleporter')):
        items.write(actors,3,f'missile{number}',tfcactors.team(goldactors.load(3,model),0x96,0xa0))
    hud.build_hud(source, root/'hud')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
