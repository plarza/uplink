"""Extra stock characters, portraits and class equipment for title packs."""
from pathlib import Path
from io import BytesIO
import lzma
import sys

from PIL import Image
import goldactors
import goldmotion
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


def main(dist):
    root = dist/'Games'
    idactors.OUT = root/'actors'
    source = idworld.ROOT
    for game, names in enumerate([Q3, CS, ET, TFC]):
        gallery = root/'faces'/str(game)
        gallery.mkdir(parents=True, exist_ok=True)
        for n, name in enumerate(names, 1):
            target = root/'actors'/str(game)/f'player{n}'
            if game == 0:
                base = 'models/players/'+name+'/'
                icon = BytesIO(idworld.read(idworld.archives('q3', False)[0], base+'icon_default.tga'))
                if n > 1:
                    q3motion.bake(target, None, base)
            elif game == 1:
                icon = source/'cs16/cstrike/gfx/vgui'/f'{name}.tga'
                if n > 2:
                    goldactors.export(dist, game, target.name, name)
                    goldmotion.FIRE[name] = 'ak47' if n%2 else 'carbine'
                    motion = goldmotion.bake(game, name)
                    (target/'motion.bin.lzma').write_bytes(lzma.compress(motion.tobytes(), preset=0))
            elif game == 2:
                icon = BytesIO(idworld.read(idworld.archives('et', False)[0], 'gfx/limbo/ic_'+name+'.tga'))
            else:
                icon = source/'tfc/tfc/gfx/vgui'/f'640_{name}blue.tga'
            with Image.open(icon) as src:
                image = src.convert('RGBA')
                image.thumbnail((256,256),Image.Resampling.LANCZOS)
                image.save(gallery/f'{n}.png',optimize=True)
            print(name,flush=True)
    tfcactors.feign(root / "actors")
    for number, model in ((17,'sentry1'),(26,'ngrenade'),(27,'detpack'),(28,'dispenser'),(29,'sentry2'),(30,'sentry3'),(31,'base'),(32,'teleporter'),(33,'teleporter')):
        items.write(root/'actors',3,f'missile{number}',goldactors.load(3,model,False))
    # What you build yourself is blue.
    for number, model in ((40,'sentry1'),(41,'sentry2'),(42,'sentry3'),(43,'teleporter'),(44,'teleporter')):
        items.write(root/'actors',3,f'missile{number}',tfcactors.team(goldactors.load(3,model,False),0x96,0xa0))
    hud.build_hud(source, root/'hud')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
