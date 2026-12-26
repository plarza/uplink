<p align="center"><img src="assets/icon.png" width="104" height="104" alt=""></p>

<h1 align="center">Uplink</h1>

<p align="center">Low-latency voice, calls and screen sharing on a server you run.<br>A native Mac client and a 1.4 MB Linux server, written from scratch in <a href="https://github.com/anomalyco/blood">Blood</a>.</p>

<p align="center"><img src="docs/uplink.webp" width="620" alt="The main window: channels on the left, the selected person on the right, the event log below"></p>

- Opus voice at 96 kbit/s, or 256 kbit/s stereo in music channels
- 1440p60 screen sharing in hardware HEVC, with the shared app's sound
- Private calls, camera, direct messages, file sharing, recording, pokes
- Global push-to-talk, per-person volume, echo cancellation
- One UDP port, which it can share with a web server on 443

**[Download for Mac](https://github.com/plarza/uplink/releases/latest/download/Uplink.dmg)** (Apple silicon, macOS 15 or later). It updates itself from GitHub releases.

## Numbers

Two clients and a server on one M5 Mac, December 2026. CPU is a share of one core.

| | |
|---|---|
| Voice, microphone to speaker | 48 ms, plus the audio hardware |
| Voice with 3% loss each way, 40 ms RTT and jitter | 104 ms |
| 1440p60 screen, capture to decoded frame | 10 ms |
| Client idle | 0.01% CPU, 35 MB |
| Client in a conversation | 3.5% CPU |
| Server idle | 1 to 2 wakeups a second, 1.5 MB |

## How it works

### Transport

Everything goes over one UDP socket. A connection opens with a Noise XX handshake (X25519, AES-256-GCM, SHA-256). The server's public key is in the invite link, so there's no certificate authority and nobody can sit in the middle. After that each datagram is a type byte, a connection number, a 64-bit counter and an AES-GCM payload. The counter is the nonce, and a sliding window of 1024 rejects replays. Connections are found by number rather than address, so moving from Wi-Fi to a hotspot doesn't drop the call.

Inside there are two reliable, ordered streams, one for control and chat and one for files, so a large file never holds up a message. Voice and video are sent as plain datagrams beside them. A lost voice packet delays nothing behind it.

### Voice

The microphone goes through macOS's voice processing for echo and noise, then to Opus in 10 ms frames. On a clean line it uses the low-delay mode. Once packets are really being lost it switches to a mode with in-band error correction. Every packet also carries Opus's deep redundancy: a compact description of the last 200 ms, enough to rebuild a gap from whichever packet arrives next.

The jitter buffer keeps a histogram of how late packets arrive and waits just long enough for 97% of them. When that changes, it adds or cuts one pitch period where the waveform matches itself, so playback speeds up or slows down without a click.

### Screens

ScreenCaptureKit captures and VideoToolbox encodes, in its low-latency mode with no frame reordering. Frames are paced onto the wire over a few milliseconds instead of in bursts. A missing packet is asked for again, first from the server, which keeps the last 4096 of each stream. If it's too late for that, the encoder predicts the next frame from a long-term reference the viewer has confirmed it holds. That repairs the picture without sending a full keyframe. The bitrate follows each viewer's queueing delay and loss.

### Client

The interface is an immediate-mode toolkit drawn by one Metal pipeline: rounded boxes, glyphs, icons and video as instanced quads. AppKit provides the window, menu bar and input. Nothing is redrawn unless something changed, and the threads sleep until there's work, which is why it costs nothing when idle.

### Server

One thread, one event loop, no database. The protocol core does no I/O: it takes datagrams and a clock and returns datagrams, so the tests run whole conversations with loss and reordering in memory. The server forwards voice and video without decoding them. State is a JSON file, replaced atomically.

### Updates

The app reads a small manifest from the latest GitHub release when it opens and every four hours after that. It downloads the DMG, checks its SHA-256, and requires the app inside to carry our Developer ID signature. The new version is swapped in when you quit.

## Run a server

Get the static binary for x86-64 or ARM from the [latest release](https://github.com/plarza/uplink/releases/latest). It needs nothing else on the machine.

```sh
uplinkd --dir /var/lib/uplink --name Home      # prints a one-time admin link
uplinkd invite --dir /var/lib/uplink           # prints a link for a friend
```

It listens on UDP 9987 and asks the router to forward it, over NAT-PMP or UPnP. `--port`, `--address` and `--no-router` change that.

There's a flake for NixOS:

```nix
imports = [ inputs.uplink.nixosModules.default ];
services.uplink = {
  enable = true;
  address = "voice.example.com:443";
  share443 = true;
};
```

`share443` puts Uplink on UDP 443 next to a web server that's already using it for HTTP/3. The first byte of a QUIC packet is always 64 or more, and Uplink's is 1 to 4, so [an nftables rule](server/share-443.nft) can send each to the right program. Neither sees the other's traffic, and there's no proxy in the path.

## Security

- **Joining** takes a 128-bit code from an invite link. An admin can replace the code, which kills every old link. People who have already joined are known by their key.
- **Encryption** is between each client and the server, not end to end. Whoever runs the server could listen.
- **Roles** are admin, member and guest. Guests are off by default, and aren't shown anyone's IP address.
- The cryptography comes from Blood's standard library, which hasn't had an outside audit.

## Build

You need Blood 0.0.23, Xcode, zig and uv.

```sh
./build.sh                       # dist/Uplink.app
./build.sh server                # and static Linux servers
blood test client server wire
```

| | |
|---|---|
| `wire/` | the protocol: handshake, encrypted link, loss repair, messages |
| `server/` | `uplinkd` |
| `client/` | the Mac app |
| `art/` | sources for the icons, sounds and disk image |
