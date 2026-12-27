#!/bin/sh
# Packs dist/server/Games, the maps a server needs, into one archive for a deployment.
# It unpacks as Games in the server's --dir. A map without its liquid file still
# loads, with no water, slime or lava in it, so a missing one stops the build here.
set -eu
cd "$(dirname "$0")/.."
games=${1:-dist/server/Games}; out=${2:-dist/uplinkd-games.tar.gz}
wet="1 2 5 6 7 8 9 11 16 20 21 22 25 26 27" # Quake III maps with liquid, by map number
for map in $wet; do
    [ -s "$games/$map/q3-liquid.bin" ] || { echo "Map $map has no q3-liquid.bin. Run: python3 games/q3liquid.py $games" >&2; exit 1; }
done
for map in "$games"/*/; do
    for file in collision.bin entities.json; do
        [ -s "$map$file" ] || { echo "$map has no $file" >&2; exit 1; }
    done
done
# The server refuses a player whose pack is not the one these maps were made with.
python3 games/stamp.py --check "$games" client/game_pack_catalog.blood
# Lifts and doors came with the last map format. Maps without any are an old bake,
# with other floors than the ones the client's pack draws and predicts.
find "$games" -name movers.bin | grep -q . || { echo "$games is an old bake. Bake it again, together with the client's pack." >&2; exit 1; }
COPYFILE_DISABLE=1 tar -C "$(dirname "$games")" --uid 0 --gid 0 -cf - "$(basename "$games")" | gzip -9 > "$out.part"
mv "$out.part" "$out"
echo "$out: $(ls -d "$games"/[0-9]* | wc -l | tr -d " ") maps, $(stat -f %z "$out" 2>/dev/null || stat -c %s "$out") bytes"
