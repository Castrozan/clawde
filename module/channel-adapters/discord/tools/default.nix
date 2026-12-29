{
  pkgs,
  lib,
  homeDir,
  discordChannelEnvDirectoryFor,
}:
let
  discordMcp = pkgs.callPackage ./discord-mcp { };

  channelIdentifierVariable = "CLAWDE_CHANNEL_IDENTIFIER";

  serveToolsScriptFor =
    { name, agent }:
    pkgs.writeShellScript "serve-discord-tools-${name}" ''
      export PYTHONPATH=${../scripts}
      exec ${pkgs.python312}/bin/python3 -P ${../scripts/serve_discord_tools.py} \
        --server ${lib.getExe discordMcp} \
        --token-file ${lib.escapeShellArg "${homeDir}/.secrets/${toString agent.channel.discord.botTokenSecretName}"} \
        --state-directory ${lib.escapeShellArg (discordChannelEnvDirectoryFor name)} \
        --tools ${lib.escapeShellArg (lib.concatStringsSep "," agent.channel.discord.tools)}
    '';

  serverDefinitionByHarness = command: {
    claude.command = command;
    codex = {
      inherit command;
      env_vars = [ channelIdentifierVariable ];
    };
    opencode = {
      type = "local";
      command = [ command ];
      enabled = true;
    };
  };
in
{
  discordToolServersFor =
    {
      name,
      harnessName,
      agent,
    }:
    lib.optionalAttrs (agent.channel.discord.tools != [ ]) {
      discord =
        (serverDefinitionByHarness (
          toString (serveToolsScriptFor {
            inherit name agent;
          })
        )).${harnessName};
    };
}
