{
  pkgs,
  lib,
  homeDir,
  harnesses,
  discordCommand,
}:
let
  runtimeLocations = import ../../lib/runtime-locations.nix { inherit homeDir; };
  secretsDirectory = "${homeDir}/.secrets";

  waitForSecretScript = pkgs.writeShellScript "wait-for-discord-bot-token-secret" (
    builtins.readFile ./scripts/wait-for-secret.sh
  );

  discordChannelEnvDirectoryFor = name: "${homeDir}/.claude/channels/discord/${name}";

  bridgePythonEnvironment = pkgs.python312.withPackages (pythonPackages: [
    pythonPackages.discordpy
  ]);

  discordBridgeIdentifyingArgumentsFor =
    name: "--agent-name ${lib.escapeShellArg name} --launch-config";

  discordBridgeProcessMatchPatternFor =
    name: "bridge.py ${discordBridgeIdentifyingArgumentsFor name}";

  hubSocketPathFor = name: "${discordChannelEnvDirectoryFor name}/hub.sock";

  sandboxSpecificationAttributesFor =
    {
      name,
      agent,
      workspaceDirectory,
    }:
    let
      harnessPaths = map (
        harnessName: harnesses.${harnessName}.oneShotTurnPathsFor { inherit name workspaceDirectory; }
      ) (lib.unique ([ agent.harness ] ++ agent.harnessFallbackChain));
      pathsOf = kind: lib.concatMap (paths: paths.${kind}) harnessPaths;
    in
    {
      executable = lib.getExe pkgs.bubblewrap;
      home_directory = homeDir;
      read_only_paths = lib.unique (
        [
          (runtimeLocations.agentInstructionsFile name)
          (discordChannelEnvDirectoryFor name)
        ]
        ++ agent.skillDirectories
        ++ pathsOf "readOnly"
        ++ agent.channel.discord.sandbox.readOnlyPaths
      );
      writable_directories = lib.unique ([ workspaceDirectory ] ++ pathsOf "writableDirectories");
      writable_files = lib.unique (pathsOf "writableFiles");
      network = {
        pasta = lib.getExe' pkgs.passt "pasta";
        ip = lib.getExe' pkgs.iproute2 "ip";
        shell = pkgs.runtimeShell;
        reachable_loopback_ports = agent.channel.discord.sandbox.reachableLoopbackPorts;
      };
    };

  sandboxSpecificationFor =
    arguments:
    assert lib.assertMsg pkgs.stdenv.hostPlatform.isLinux
      "clawde: agent ${arguments.name} enables the Discord turn sandbox, which needs Linux.";
    pkgs.writeText "clawde-discord-turn-sandbox-${arguments.name}.json" (
      builtins.toJSON (sandboxSpecificationAttributesFor arguments)
    );

  discordBridgeCommandFor =
    {
      name,
      agent,
      workspaceDirectory,
      launchConfigPath,
    }:
    let
      tokenFile = lib.escapeShellArg "${secretsDirectory}/${toString agent.channel.discord.botTokenSecretName}";
      hasToken = agent.channel.discord.botTokenSecretName != null;
      waitForTokenPrefix = lib.optionalString hasToken "${waitForSecretScript} ${tokenFile} && ";
      tokenAssignment = lib.optionalString hasToken "DISCORD_BOT_TOKEN=$(cat ${tokenFile}) ";
      sandboxFlag = lib.optionalString agent.channel.discord.sandbox.enable "--sandbox-specification ${
        sandboxSpecificationFor { inherit name agent workspaceDirectory; }
      }";
      rotationFlag = lib.optionalString agent.dailySessionRotation "--daily-session-rotation";
      conversationFlag =
        lib.optionalString (agent.channel.discord.conversation == "channel")
          "--conversation-per-channel --concurrent-replies ${toString agent.channel.discord.concurrentReplies}";
      progressFlag = lib.optionalString agent.channel.discord.showProgress "--show-progress";
      hubSocketFlag = "--hub-socket ${lib.escapeShellArg (hubSocketPathFor name)}";
      hubEnvironment = "DISCORD_HUB_SOCKET=${lib.escapeShellArg (hubSocketPathFor name)} PATH=${discordCommand}/bin:$PATH ";
      bridgeArguments = lib.concatStringsSep " " [
        "${./scripts/bridge.py} ${discordBridgeIdentifyingArgumentsFor name} ${lib.escapeShellArg launchConfigPath}"
        "--workspace-directory ${lib.escapeShellArg workspaceDirectory}"
        "--state-directory ${lib.escapeShellArg (discordChannelEnvDirectoryFor name)}"
        hubSocketFlag
        rotationFlag
        conversationFlag
        progressFlag
        sandboxFlag
      ];
    in
    "${waitForTokenPrefix}${tokenAssignment}${hubEnvironment}PYTHONPATH=${./scripts}:${../../scripts/harness}:${../../scripts/agent-wrapper} exec ${bridgePythonEnvironment}/bin/python3 -P ${bridgeArguments}";
in
{
  inherit
    waitForSecretScript
    discordChannelEnvDirectoryFor
    discordBridgeProcessMatchPatternFor
    discordBridgeCommandFor
    sandboxSpecificationAttributesFor
    hubSocketPathFor
    ;
}
