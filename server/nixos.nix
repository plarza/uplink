# The Uplink server on NixOS: services.uplink.enable = true.
self:
{ config, lib, pkgs, ... }:
let
  cfg = config.services.uplink;
  invite = pkgs.writeShellScriptBin "uplink-invite" ''
    [ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
    exec ${lib.getExe cfg.package} invite --dir /var/lib/uplink "$@"
  '';
  rules = pkgs.writeText "uplink.nft" (builtins.replaceStrings [ ":9987" ] [ ":${toString cfg.port}" ] (builtins.readFile ./share-443.nft));
in
{
  options.services.uplink = {
    enable = lib.mkEnableOption "the Uplink voice server";
    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.${if cfg.transcripts then "default" else "server"};
      defaultText = "the server this repository released last";
      description = "The server to run.";
    };
    transcripts = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Write down what is said in voice channels, in English. Takes a model of 475 MB, and about 900 MB of memory while people talk, half of it cache.";
    };
    name = lib.mkOption {
      type = lib.types.str;
      default = config.networking.hostName;
      description = "The name of a new server. An admin can change it in the app.";
    };
    port = lib.mkOption {
      type = lib.types.port;
      default = 9987;
      description = "The UDP port it listens on.";
    };
    address = lib.mkOption {
      type = lib.types.str;
      default = "";
      example = "voice.example.com:443";
      description = "How people reach it. Empty: the public address it finds by itself.";
    };
    share443 = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Also answer on UDP port 443, beside a web server that uses it for HTTP/3. No other port has to be open to the internet.";
    };
    router = lib.mkOption {
      type = lib.types.bool;
      default = !cfg.share443;
      defaultText = "unless it shares port 443";
      description = "Ask the router to open the port.";
    };
    slice = lib.mkOption {
      type = lib.types.str;
      default = "system.slice";
      description = "The systemd slice it runs in.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ invite ];
    networking.firewall.allowedUDPPorts = [ cfg.port ] ++ lib.optional cfg.share443 443;

    systemd.services.uplink = {
      description = "Uplink voice server";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];
      serviceConfig = {
        ExecStart = lib.escapeShellArgs (
          [ (lib.getExe cfg.package) "--dir" "/var/lib/uplink" "--port" (toString cfg.port) "--name" cfg.name ]
          ++ lib.optionals (cfg.address != "") [ "--address" cfg.address ]
          ++ lib.optional (!cfg.router) "--no-router"
        );
        Restart = "always";
        RestartSec = 2;
        Slice = cfg.slice;
        DynamicUser = true;
        StateDirectory = "uplink";
        StateDirectoryMode = "0700";
        UMask = "0077";
        # Voice goes before other work.
        Nice = -10;
        CapabilityBoundingSet = "";
        LockPersonality = true;
        MemoryDenyWriteExecute = true;
        NoNewPrivileges = true;
        PrivateDevices = true;
        PrivateTmp = true;
        ProtectControlGroups = true;
        ProtectHome = true;
        ProtectKernelModules = true;
        ProtectKernelTunables = true;
        ProtectSystem = "strict";
        RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_UNIX" "AF_NETLINK" ];
        SystemCallArchitectures = "native";
      };
    };

    # A table of its own, so it works beside any firewall.
    systemd.services.uplink-share-443 = lib.mkIf cfg.share443 {
      description = "Uplink on UDP port 443, beside the web server";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-pre.target" "firewall.service" "nftables.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = "${pkgs.nftables}/bin/nft -f ${rules}";
        ExecStop = "${pkgs.nftables}/bin/nft delete table inet uplink";
      };
    };
  };
}
