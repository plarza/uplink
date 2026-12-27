{
  description = "Uplink's server: the program of the last release, and a NixOS module that runs it";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      # Written by scripts/release.sh.
      release = builtins.fromJSON (builtins.readFile ./server/release.json);
      # What the scribe listens with. It changes far less often than the programs, so it is not part of a release.
      model = builtins.fromJSON (builtins.readFile ./server/scribe.json);
      each = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ];
    in
    {
      packages = each (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          cpu = { x86_64-linux = "x86_64"; aarch64-linux = "arm64"; }.${system};
          program = "uplinkd-linux-${cpu}";
          scribe = "uplinkd-scribe-linux-${cpu}";
        in
        {
          # The server with what it needs to write transcripts: another program, and a model of 475 MB.
          default = pkgs.symlinkJoin {
            name = "uplinkd-${release.version}";
            paths = [ self.packages.${system}.server ];
            postBuild = ''
              rm $out/bin/uplinkd
              install -m755 ${self.packages.${system}.server}/bin/uplinkd $out/bin/uplinkd
              install -m755 ${pkgs.fetchurl {
                url = "https://github.com/plarza/uplink/releases/download/v${release.version}/${scribe}";
                sha256 = release.${scribe};
              }} $out/bin/uplinkd-scribe
              # The maps as one link. Servers up to 0.7.0 take a map whose files are links for a damaged one.
              rm -r $out/share/uplink/Games
              ln -s ${self.packages.${system}.server}/share/uplink/Games $out/share/uplink/Games
              ln -s ${pkgs.fetchurl { name = "scribe.gguf"; url = model.url; sha256 = model.model; }} $out/share/uplink/scribe.gguf
            '';
            meta.mainProgram = "uplinkd";
          };
          server = pkgs.stdenvNoCC.mkDerivation {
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
