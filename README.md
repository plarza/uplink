<p align="center"><img src="assets/icon.png" width="104" height="104" alt=""></p>

<h1 align="center">Uplink</h1>

<p align="center">Voice chat for you and your friends, on your own server. It looks like 2009 and runs like now.</p>

<p align="center"><img src="docs/uplink.webp" width="600" alt="Two people in a channel, one of them sharing their screen"></p>

You can talk, call someone, share your screen or camera, send files and poke people.

## Get it

Download [Uplink.zip](https://github.com/plarza/uplink/releases/latest/download/Uplink.zip), unzip it and drag Uplink to Applications. You need a Mac with Apple silicon and macOS 15 or later.

Then click the invite link your friend sent you, or paste it here:

<p align="center"><img src="docs/welcome.webp" width="560" alt="The first screen: your name, and a box for an invite link"></p>

## Use it

Point at a channel and press Join. Everyone in the same channel hears each other.

Click someone to call, message or poke them, or to make them louder or quieter. Drop a file on the window to share it. The line at the bottom of the window always says whether people can hear you.

If you're not sure what a symbol means, it's in the Help menu:

<p align="center"><img src="docs/guide.webp" width="480" alt="The help window, with every symbol, and the keyboard shortcuts"></p>

## Run a server

The server is one small program for Linux, with nothing else to install. It uses about 1 MB of memory. Get `uplinkd-linux-x86_64` or `uplinkd-linux-arm64` from the [latest release](https://github.com/plarza/uplink/releases/latest) and start it:

```sh
chmod +x uplinkd-linux-x86_64
./uplinkd-linux-x86_64 --dir uplink-data --name Home
```

It prints a link that makes you the admin. After that you can invite people from the app. It listens on UDP port 9987, and asks your router to open it.

On NixOS, add this repository to your flake's inputs:

```nix
imports = [ inputs.uplink.nixosModules.default ];
services.uplink.enable = true;
```

If you already have a web server on port 443, Uplink can share that port with it, so you don't have to open another one:

```nix
services.uplink.share443 = true;
services.uplink.address = "voice.example.com:443";
```

Elsewhere, [`share-443.nft`](server/share-443.nft) does the same.

## Is it private?

Only people with an invite link can join, and an admin can change the link at any time. Everything you say and send is encrypted on its way to the server and from it. The server passes it on, so whoever runs the server could listen in.

## Build it

It's written in [Blood](https://github.com/anomalyco/blood). You need Blood 0.0.23, Xcode and zig.

```sh
./build.sh           # dist/Uplink.app
./build.sh server    # and the Linux servers
blood test client server wire
```
