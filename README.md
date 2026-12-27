<p align="center"><img src="assets/icon.png" width="104" height="104" alt=""></p>

<h1 align="center">Uplink</h1>

<p align="center">Self-hosted voice chat and screen sharing for macOS.</p>

<p align="center">
<a href="https://github.com/plarza/uplink/releases/latest/download/Uplink.dmg"><b>Download</b></a> ·
<a href="#run-a-server">Run a server</a> ·
<a href="https://github.com/plarza/uplink/releases">Releases</a>
</p>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/uplink-dark.webp"><img src="docs/uplink.webp" width="720" alt="Uplink's main window"></picture></p>

## Features

- Opus voice at 96 kbit/s, or 256 kbit/s stereo in music channels
- Screen sharing at 1440p60 in hardware HEVC, with audio and its own volume
- Light and dark, by itself or as you choose
- Private calls, camera, direct messages and file sharing
- Voice isolation, echo cancellation, deafen, global push-to-talk and per-person volume
- Transcripts of what is said, by name and word for word, written on your own server and kept: read along, scroll back, export
- Recording, pokes and spoken announcements
- Encrypted connections
- [Fun](docs/fun.md): Quake III Arena, Counter-Strike 1.6, Enemy Territory and Team Fortress Classic in the channel list, up to 64 players a map, beside the call
- 2.1 MB static Linux server on a single UDP port
- Native Mac app that uses 35 MB of memory

## Install

Requires an Apple silicon Mac with macOS 15 or later.

1. Download [Uplink.dmg](https://github.com/plarza/uplink/releases/latest/download/Uplink.dmg).
2. Drag Uplink to Applications.
3. Open an invite link, or paste one into the app.

Updates install automatically.

## Run a server

Download the binary for [x86-64](https://github.com/plarza/uplink/releases/latest/download/uplinkd-linux-x86_64) or [ARM](https://github.com/plarza/uplink/releases/latest/download/uplinkd-linux-arm64):

```sh
curl -Lo uplinkd https://github.com/plarza/uplink/releases/latest/download/uplinkd-linux-x86_64
chmod +x uplinkd
./uplinkd --dir ./data --name Home
```

The first run prints an admin link. Open it on your Mac to join.

To invite someone, use the Invite button in the app, or run:

```sh
./uplinkd invite --dir ./data
```

### Options

| Option | Default | |
|---|---|---|
| `--dir DIR` | `./uplink-data` | Where data is stored |
| `--port N` | `9987` | UDP port |
| `--name NAME` | | Name of a new server |
| `--address HOST[:PORT]` | detected | Public address used in invite links |
| `--no-router` | | Don't open the port with NAT-PMP or UPnP |

To host games, also unpack [uplinkd-games.tar.gz](https://github.com/plarza/uplink/releases/latest/download/uplinkd-games.tar.gz) (24 MB) in the `--dir` folder.

To write transcripts, put [uplinkd-scribe](https://github.com/plarza/uplink/releases/latest) for your processor beside `uplinkd`, under that name, and [the model](server/scribe.json) in the same folder as `scribe.gguf` (475 MB, English). It needs an x86-64 processor from 2013 or later or a 64-bit ARM one from 2018 or later, takes only time that nothing else wants, and sends nothing anywhere. Four cores of a 2018 desktop processor write ten times as fast as people talk. Admins turn it off for a channel in Edit Channel. Transcripts are in `transcripts` in the `--dir` folder, one file a channel and day.

If your router doesn't support NAT-PMP or UPnP, forward UDP 9987 to the server.

### NixOS

```nix
imports = [ inputs.uplink.nixosModules.default ];

services.uplink = {
  enable = true;
  address = "voice.example.com:443";
  share443 = true;
  transcripts = true; # the default
};
```

`share443` lets Uplink share UDP 443 with a web server that uses HTTP/3. See [`server/share-443.nft`](server/share-443.nft).

## Performance

Measured with two clients and a server on an M5 Mac.

| | |
|---|---|
| Voice latency | 48 ms |
| Voice latency with 3% packet loss and 40 ms ping | 104 ms |
| 1440p60 screen latency | 10 ms |
| App, idle | 0.01% CPU, 35 MB |
| App, in a conversation | 3.5% CPU |
| Server, idle | 1.5 MB |

Voice latency excludes the audio hardware.

## Security

- Connections use Noise XX with X25519 and AES-256-GCM.
- Encryption is between each client and the server, not end to end.
- Invite links contain the server's public key. Resetting the link disables old ones.
- The cryptography hasn't been independently audited.

## Building

Requires [Blood](https://github.com/anomalyco/blood) 0.0.23, Xcode, zig and uv.

```sh
./build.sh          # dist/Uplink.app
./build.sh server   # also builds the Linux servers
blood test client server wire
```

| Directory | |
|---|---|
| `client/` | Mac app |
| `server/` | Linux server |
| `wire/` | Network protocol |
| `games/` | Converters that make the game pack |
| `art/` | Icon, sound and disk image sources |
