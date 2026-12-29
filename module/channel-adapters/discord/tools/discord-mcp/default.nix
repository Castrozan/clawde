{
  lib,
  buildNpmPackage,
  importNpmLock,
  makeWrapper,
  nodejs_22,
}:
buildNpmPackage {
  pname = "discord-mcp";
  inherit (lib.importJSON ./package.json) version;
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./package.json
      ./package-lock.json
    ];
  };
  nodejs = nodejs_22;
  npmDeps = importNpmLock { npmRoot = ./.; };
  inherit (importNpmLock) npmConfigHook;
  npmFlags = [ "--ignore-scripts" ];
  dontNpmBuild = true;
  nativeBuildInputs = [ makeWrapper ];
  installPhase = ''
    runHook preInstall
    mkdir -p $out/lib $out/bin
    cp -r node_modules $out/lib/node_modules
    makeWrapper ${lib.getExe nodejs_22} $out/bin/discord-mcp \
      --add-flags $out/lib/node_modules/@djsk/discord-mcp/dist/bin.mjs
    runHook postInstall
  '';
  meta = {
    description = "Discord tool server with channel and tool allowlists";
    homepage = "https://github.com/otnc/discord-mcp-cli";
    license = with lib.licenses; [
      mit
      asl20
    ];
    mainProgram = "discord-mcp";
  };
}
