# Uplink's game archive

One download, `fun.upa`, holds all four games. One command builds it:

    ./build.sh packs            # from the originals in ~/Downloads/games
    ./build.sh packs --as-is    # from the converted tree of last time

| Step | Script |
|---|---|
| Convert the originals: maps, models, pictures, sounds, menus. Take what changed into the authored tree | `games/packs.py`, `games/maps.py` and the generators it lists |
| Turn the authored tree into the shipping one | `games/squeeze.py`, encoders in C in `codec/` |
| Write the archive | `codec/upa.c` |
| Open it with the client's own unpacker, compare every file, decode every picture and shape, compare the walls with the server's | `tool.blood`, `games/check.py` |
| Put the archive, its unpacked copy and the stamped server maps in `dist/`, the size and digest in the client's catalog | `games/packs.py` |

`dist/` and the catalog change only after every check passed. The same input gives the same archive, byte for byte. Nothing is published.
The working data stays outside the repo, in `~/.cache/uplink-fun/packer`. `games/packs.py` says what is in it. The pictures are encoded on
a Linux machine over ssh (`--host`, empty for this Mac), and not at all when none changed. Needs `uv`, `ffmpeg` with libopus, `cc` and Blood.
`menu/0/heads.png`, the scoreboard heads of Quake III, is a picture of our own renderer and has no generator. It is in the authored tree only.

`tool.sh OUT` builds the client's decoders as a command: `OUT --unpack ARCHIVE STAGE`.
Decoders are Blood in `client/game_image`, `game_geometry`, `game_archive` and `game_pack_sounds`. No outside codec is needed except Opus for sound.

| Tag | Holds | How |
|---|---|---|
| UTX1 | `textures.bin`: probability tables, then every world and model picture | Cosine blocks of 4 to 32 pixels, colour predicted from brightness, contexts from coded neighbours, four rANS states that take turns. The numbers of a block are read by diagonals, so that a decoder works out the odds of a whole diagonal at once. The CPU reads the numbers, the GPU draws the picture. The tables are trained on the whole bank, so small pictures pay for none. |
| UTXI | one picture file, using the tables of `textures.bin` | same |
| UTM1 | map mesh | Corner references, then positions, texture and light coordinates predicted from planes already seen. 1/64 unit, 1/4096 repeat. |
| UTH1 | collision hulls | Repeated and opposite planes by reference. Facets of curves are stored as their triangle. |
| UTA1 | vertex animation | Each vertex follows the two nearest to it. 1/32 unit. Expanded at install. |
| UTK1 | skeleton clips | Each bone as a turn and a place against the bone it follows best, changes only. Expanded at install. |
| UTP1 | a large mesh or hull set | Slices of 16384 triangles or 131072 words, coded apart so that cores share the work. |
| UTR1 | a resource expanded at install | raw bytes, or UPK1, a table of the rows that differ. Compressed only inside the archive |
| UTS1 | long ambient sound | Opus, written out as WAV once by the pack thread |
| UPA3 | the archive | One shared LZ history with adaptive binary coding for all plain files. Files with a tag above pass through. Runs of 64 bytes or more that two of them share are stored once. XXH64 of the result, SHA-256 pinned by the client. |

Quality is a quantiser step of 2^((q-16)/8), chosen in `squeeze.py` from how many texels
a surface shows per world unit. Grain replaces detail that rounded away, except in light,
skies and art. Dark pictures get finer steps, because the game lights them up to four times
brighter. Light is coded as its square root. Pictures come from the lossless originals where
`--sources` has them: that is sharper, and smaller than coding AVIF's own noise.

Encoders decode their own output and stop on any difference. The unpacked result is then
decoded again, every file, by the client's decoder. Damaged input is rejected or gives a
wrong picture. It never traps (`blood test client -k archive`, `-k "encoder's own"`).

The map bakers have their own tests: `cd games; uv run --with numpy --with pillow python -m unittest test_idworld_static test_worldstages`.
