**Mac:** open `Uplink.dmg` and drag Uplink to Applications (Apple silicon, macOS 15 or later). Older versions from 0.3.0 update themselves.

**Server:** `uplinkd-linux-x86_64` or `uplinkd-linux-arm64`. [How to run one](https://github.com/plarza/uplink#run-a-server).

**Server game maps:** a server that hosts Fun also needs `uplinkd-games.tar.gz`, about 25 MB. Unpack it in the server's `--dir`, so the maps are in `Games/0`, `Games/1` and so on. The release script makes it from `dist/server/Games`, and the NixOS package installs it by itself. The archive includes `q3-liquid.bin` for the 15 Quake III maps with water, slime or lava. Without that file a map loads, but nobody swims, drowns or burns in it, so the script stops if one is missing. `Games/pack.txt` names the client pack the maps belong to and lists every file. A server refuses to open a game when a file is missing or when the player has another pack, and says why in its log. Update the maps together with the server program.

- **Voice isolation:** everything but your voice is taken out of the microphone, on your Mac, in 15 ms. Automatic gain follows speech alone, so a quiet room is never turned up into hiss and whistling
- Much less delay on headphones: macOS's voice processing, which holds a voice back 63 ms, is now used only where the microphone can hear the speakers
- Voices no longer warble or break up on a busy Wi-Fi: a late packet is played instead of being replaced
- Joining, unmuting and changing devices no longer cut the sound, and unmuting is instant
- **Fun:** Quake III Arena, Counter-Strike 1.6, Wolfenstein: Enemy Territory and Team Fortress Classic, 83 maps, inside Uplink. Click a game in the channel list. The first time, it downloads one 85 MB pack for all four
- Every map is its own lobby with up to 64 players: endless deathmatch, join and leave when you like, and your call goes on
- Each game has its own menus, characters, weapons, sounds, scoreboard and typed chat
- Voice no longer skips when the Mac is busy
- 0.4.2 fixes silence on a new Mac until macOS's microphone question was answered. The question now comes when you join someone, and you hear everything meanwhile
- 0.4.2 also fixes a tooltip that could stay on screen through a match, controls that stayed held after they were gone, and addresses with an impossible port connecting to another one
- 0.4.1 drops everything kept for earlier versions. Apps before 0.4.1 cannot join a 0.4.1 server, for calls or games, and are told to update
