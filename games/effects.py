"""Convert the in-use game effects to Uplink's indexed Opus packet format."""
from functools import partial
from pathlib import Path
import struct
import sys

sounds = {
'q3': 'melee/fstatck machinegun/machgf1b shotgun/sshotf1b grenade/grenlf1a rocket/rocklf1a lightning/lg_fire railgun/railgf1a plasma/hyprbf1a bfg/bfg_fire',
'cs': 'knife_slash1 usp1 ak47-1 m4a1-1 awp1 deagle-1 mp5-1 m3-1 gren_cock1 glock18-1 p228-1 fiveseven-1 elite_fire mac10-1 tmp-1 p90-1 ump45-1 xm1014-1 galil-1 famas-1 scout_fire-1 sg552-1 aug-1 g3sg1-1 sg550-1 m249-1 gren_cock1 gren_cock1',
'et': 'knife/knife_slash1 luger/luger_fire mp40/mp40_fire thompson/thompson_fire rocket/rocket_fire mg42/mg42_fire flamethrower/flame_fire mortar/mortar_fire grenade/gren_throw k43/k43_fire fg42/fg42_fire sten/sten_fire garand/m1_fire colt/colt_fire k43/k43_fire garand/m1_fire grenade/gren_throw grenade/gren_throw grenade/gren_throw knife/knife_slash2 grenade/bounce_soft1 grenade/bounce_wood1 airstrike/airstrike_expl_1 garand/m1_fire_grenade',
'tfc': 'cbar_miss1 sbarrel1 dbarrel1 spike1 spike2 rocketfire1 glauncher glauncher asscan2 sniper hks1 flmfire2 rocketfire1 dartgun cbar_miss1 railgun cbar_miss1 cbar_miss1 gren_cock1 gren_cock1 gren_cock1 gren_cock1 gren_cock1 gren_cock1 gren_cock1'
}

# fx{title}_{cue}. ET's shipped player/default contains only blank.opus.
# Use its own physical impact and equipment sounds for the missing cues.
cues = 'jump land step1 step2 switch pickup boom hurt death'.split()
effects = {
    'q3': 'player/sarge/jump1 player/land1 player/footsteps/step1 player/footsteps/step2 weapons/change items/holdable weapons/rocket/rocklx1a player/sarge/pain75_1 player/sarge/death1',
    'cs': 'player/pl_jump1 player/pl_jumpland2 player/pl_step1 player/pl_step2 weapons/de_deploy items/gunpickup2 weapons/hegrenade-1 player/bhit_flesh-1 player/die1',
    'et': 'player/footsteps/stone_jump player/footsteps/stone4 player/footsteps/stone1 player/footsteps/stone2 weapons/misc/change weapons/misc/silence_off weapons/grenade/gren_expl player/land_hurt player/gib',
    'tfc': 'player/pl_jump2 player/pl_jumpland2 player/pl_step1 player/pl_step2 weapons/scock1 items/ammopickup1 weapons/explode3 player/pain1 player/death1',
}
special = {
    'q3': dict(hit='feedback/hit', plasma='weapons/plasma/plasmx1a', health='items/n_health', armor='items/armourfield', quad='items/quaddamage'),
    'cs': dict(flash='weapons/flashbang-1', smoke='weapons/sg_explode'),
    'et': dict(rocket='weapons/rocket/rocket_expl', dynamite='weapons/dynamite/dynamite_expl'),
    'tfc': dict(conc='weapons/concgren_blast1', emp='weapons/emp_1', fire='weapons/flmgrexp'),
}


def entries():
    for title, (game, names) in enumerate(sounds.items()):
        for weapon, stem in enumerate(names.split(), 1):
            yield f'gun{title}_{weapon}', game, 'weapons/' + stem
        stems = effects[game].split()
        if len(stems) != len(cues):
            raise ValueError(game)
        bank = dict(zip(cues, stems))
        for cue, stem in (bank | special[game]).items():
            yield f'fx{title}_{cue}', game, stem


def encode(name, data):
    """Remove Ogg pages, retaining packet boundaries across lacing segments."""
    at = 0
    packets = []
    packet = bytearray()
    while at < len(data):
        if data[at:at+4] != b'OggS' or at + 27 > len(data):
            raise ValueError(f'{name}: malformed Ogg page')
        frames = struct.unpack_from('<Q', data, at + 6)[0]
        end = at + 27 + data[at + 26]
        lace = data[at+27:end]
        at = end
        for n in lace:
            packet.extend(data[at:at+n])
            at += n
            if n < 255:
                packets.append(bytes(packet))
                packet.clear()
    if (at != len(data) or packet or len(packets) < 3 or
            not packets[0].startswith(b'OpusHead') or not packets[1].startswith(b'OpusTags')):
        raise ValueError(f'{name}: incomplete Opus stream')
    channels, lead = struct.unpack_from('<BH', packets[0], 9)
    if channels not in (1, 2) or lead != 312 or frames <= lead:
        raise ValueError(f'{name}: incompatible with voice.sound')
    key = name.encode()
    out = bytearray(struct.pack('<BBIH', len(key), channels, frames-lead, len(packets)-2) + key)
    for pkt in packets[2:]:
        out += struct.pack('<H', len(pkt)) + pkt
    return out


def originals(game):
    """Every sound of a game by its lower case path without the ending."""
    if game in ('q3', 'et'):
        from idworld import archives
        for key, (archive, member) in archives(game, False)[0].items():
            if key.startswith('sound/') and key.endswith('.wav'): yield key[6:-4], partial(archive.read,member)
    else:
        from goldworld import MODS, ROOT
        for folder in ((ROOT/MODS[game]).parent/'valve/sound', ROOT/MODS[game]/'sound'):
            for path in folder.rglob('*'):
                if path.suffix.lower() == '.wav': yield str(path.relative_to(folder)).lower()[:-4], path.read_bytes


def main(out):
    """The clips the client plays by weapon and cue."""
    banks = {game:dict(originals(game)) for game in sounds}
    (out/'sounds').mkdir(parents=True,exist_ok=True)
    rows = []
    for name, game, stem in entries():
        (out/'sounds'/(name+'.wav')).write_bytes(banks[game][stem]())
        rows.append(f'{name}\t-\t-\t{stem}\n')
    (out/'sounds.tsv').write_text(''.join(rows))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
