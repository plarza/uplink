{
  description = "Uplink's server: the program of the last release, and a NixOS module that runs it";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      # Written by scripts/release.sh.
      release = builtins.fromJSON (builtins.readFile ./server/release.json);
      each = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ];
    in
    {
      packages = each (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          program = { x86_64-linux = "uplinkd-linux-x86_64"; aarch64-linux = "uplinkd-linux-arm64"; }.${system};
        in
        {
          default = pkgs.stdenvNoCC.mkDerivation {
            pname = "uplinkd";
            inherit (release) version;
            src = pkgs.fetchurl {
              url = "https://github.com/plarza/uplink/releases/download/v${release.version}/${program}";
              sha256 = release.${program};
            };
            dontUnpack = true;
            # The maps of the same release, where the server looks for them.
            installPhase = ''
              install -Dm755 $src $out/bin/uplinkd
            '' + nixpkgs.lib.optionalString (release ? "uplinkd-games.tar.gz") ''
              mkdir -p $out/share/uplink
              tar -xzf ${pkgs.fetchurl {
                url = "https://github.com/plarza/uplink/releases/download/v${release.version}/uplinkd-games.tar.gz";
                sha256 = release."uplinkd-games.tar.gz";
              }} -C $out/share/uplink
            '';
            meta.mainProgram = "uplinkd";
          };
        }
      );
      nixosModules.default = import ./server/nixos.nix self;
    };
}
