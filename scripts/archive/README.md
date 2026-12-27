# Uplink shared game archive

One download holds all four games. `games/squeeze.py AUTHORED/Games SHIP/Games` turns the
tree the generators write into the shipping one, then `scripts/archive/pack.sh SHIP ARCHIVE`
packs it. `pack.sh --build TOOL` builds the client's own unpacker, `TOOL --unpack ARCHIVE STAGE`.
Encoders are C in `codec/`. Decoders are Blood in `client/game_image`, `game_geometry`,
`game_archive` and `game_pack_sounds`. No outside codec is needed except Opus for sound.

| Tag | Holds | How |
|---|---|---|
| UTX1 | `textures.bin`: probability tables, then every world and model picture | Cosine blocks of 4 to 32 pixels, colour predicted from brightness, contexts from coded neighbours, four rANS states that take turns. The numbers of a block are read by diagonals, so that a decoder works out the odds of a whole diagonal at once. The CPU reads the numbers, the GPU draws the picture. The tables are trained on the whole bank, so small pictures pay for none. |
| UTXI | one picture file, using the tables of `textures.bin` | same |
| UTM1 | map mesh | Corner references, then positions, texture and light coordinates predicted from planes already seen. 1/64 unit, 1/4096 repeat. |
| UTH1 | collision hulls | Repeated and opposite planes by reference. Facets of curves are stored as their triangle. |
| UTA1 | vertex animation | Each vertex follows the two nearest to it. 1/32 unit. Expanded at install. |
| UTK1 | skeleton clips | Each bone as a turn and a place against the bone it follows best, changes only. Expanded at install. |
| UTP1 | a large mesh or hull set | Slices of 16384 triangles or 131072 words, coded apart so that cores share the work. |
| UTR1 | a resource expanded at install | raw bytes, compressed only inside the archive |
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

## UPA1, the older format, still read

All integers are little endian. The header holds four ASCII magic bytes, u32
expanded length and u64 XXH64 of the expanded stream with seed zero. The checksum
detects accidental corruption. Authenticity depends on the caller's pinned digest.

* Tags 1 through 127 introduce that many literal bytes. Zero introduces a u32
  length of at least 128 followed by literals.
* Tags 128 through 255 copy tag minus 120 bytes from a following u16 distance
  behind the current output position. Overlap repeats the source pattern.
* The expanded stream concatenates records with u16 path byte length, u32 data
  length, relative path bytes and file bytes. EOF must land on a record boundary.

The encoder sorts paths within two groups. It matches across metadata and AVIF
headers while skipping mdat payloads and already compressed files in the match
index. Skipped bytes remain inside literal runs. No external codec is needed.
Limits are 512 MiB expanded including records, 65536 files, 512 bytes per path
and 16 components. The decoder maps the archive and allocates one expanded buffer.

## Verification

`blood test client -k archive` and `-k "encoder's own"`. The squeeze itself unpacks what it packed and
compares every file, then decodes every picture and shape with the client's decoder.
