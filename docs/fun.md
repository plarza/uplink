# Fun in Uplink

Expand **Fun** in the channel tree. Click a game or use ↑ and ↓ followed by Return. Each shortcut uses the game’s own icon, available before any download. Live maps sit beside voice channels and stay visible when you collapse the four shortcuts.

![Counter-Strike open beside the channels, the chat and a live lobby](fun.png)

The first choice downloads one archive for all four games. The bar names the destination and shows progress. Hover a failed transfer for the reason. Click **Retry** or press Return to resume. Click **×** or press Escape to stop and clear the pending join. Uplink keeps partial files for the next attempt and discards a complete copy if verification fails.

Click a map to join as soon as the pack is ready. A full map shows **64/64** and accepts no new players. Click a name to see that person’s details. Both appearances of a player show the same voice status, role and sharing controls.

Game menus and matches open on the right, beside the channels and the chat. Click a name to see that person over the game, for their volume, and again to put it away. Games have a volume of their own in Settings, Sound. Click the map view to capture the mouse. Escape releases it and opens the menu. Tab opens the scoreboard. Resuming requests capture again while the window has focus. The match continues behind its menu. Changing maps or leaving a match keeps you in your voice channel.

Each game uses its own default keys: WASD and the mouse, number keys and the wheel for weapons, R to reload, Tab for scores. B buys and T sprays in Counter-Strike, L opens the limbo menu in Enemy Territory, and Shift opens the command menu in Team Fortress. Typed chat is Y in Counter-Strike and Team Fortress and T in the other two.

* **Quake III Arena**: 31 maps
* **Counter-Strike 1.6**: 31 maps
* **Wolfenstein: Enemy Territory**: 6 maps, five classes
* **Team Fortress Classic**: 15 maps, nine classes

Classes change on respawn. Scores are tied to accounts until the last player leaves the map. Leaderboard order is kills descending, deaths ascending, then player ID. The board shows active players. The shared rules are continuous deathmatch, with no rounds, bots or scripted objectives.

## Distribution

The app pins one archive by filename, byte length and SHA-256 digest in the generated client catalog. It checks the download before installing into the profile’s Fun directory.

Run `./build.sh server` for the app and both Linux executables. Use matching versions on the Macs and Linux server. Place Games in the server's data directory. The game worker runs from the same executable, sharing a single CPU at nice 16. The simulation runs at 128 Hz and sends snapshots at 32 Hz through Uplink's encrypted UDP connection.

To rebuild the pack, put the original files under ~/Downloads/games and run `./build.sh packs`. It converts everything, checks the result and writes the client catalog, see [scripts/archive](../scripts/archive/README.md). `scripts/server-games.sh` packs the server's maps and refuses maps that belong to another pack.

## Playtesting

On the development Mac, `scripts/Play Fun.command` starts a loopback-only Linux server with Docker and opens the development app with a separate profile in dist/Fun-profile. Quit that app to stop the test server. It does not host an internet match.

## Tests

All run hidden, with synthetic sound and private profiles, and need Docker.

| | |
|---|---|
| `scripts/test-fun.py` | One short match in each game, server and both clients compared frame by frame |
| `scripts/test-q3.py`, `test-cs.py`, `test-et.py`, `test-tfc.py` | Everything in one game |
| `scripts/test-first.py` | A new user: invitation, download, resume, first match, servers whose games do not fit |
| `scripts/test-network.py` | Up to 150 ms each way and 3% loss |
| `scripts/test-clip.py`, `test-movers.py` | Walls, doors and lifts on all 83 maps |

## Measured

M5 Mac, 27 December 2026. Voice with two players and a simulated sound device:

| | Voice only | During a match |
|---|---:|---:|
| Delay, median / 95% | 48 / 50 ms | 48 / 50 ms |
| Missing blocks | 0 of 39,513 | 0 of 39,572 |
| Server CPU, one core | 0.55% | 0.98% |

64 players fighting at 2880x1864, share of frames within 16.7 ms: Quake III 99.5 to 100%, Counter-Strike 99.9%, Team Fortress 100%, Enemy Territory 93 to 98%.

## Different from the originals

There are no teams, rounds, bots or objectives in any game. Enemy Territory has no building, reviving or dual pistols, and Railgun's crane and second tug stand still.
