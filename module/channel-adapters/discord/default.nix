{
  pkgs,
  config,
  lib,
  ...
}:
let
  cfg = config.clawde;
  homeDir = config.home.homeDirectory;
  secretsDirectory = "${homeDir}/.secrets";
  agentsUsingDiscord = lib.filterAttrs (_: agent: agent.channel.type == "discord") cfg.agents;
  hasEmbeddedDiscordAgents = lib.any (
    name: discordTransportForAgent cfg.agents.${name} == "embedded"
  ) (builtins.attrNames agentsUsingDiscord);

  discordTransportResolution = import ../../lib/discord-transport.nix { inherit lib; };

  discordAdapterInstructions = builtins.readFile ./instructions/discord-runtime.md;
  discordSidecarAdapterInstructions = builtins.readFile ./instructions/discord-runtime-sidecar.md;
  discordToolInstructions = builtins.readFile ./instructions/discord-tools.md;

  bridge = import ./bridge.nix {
    inherit pkgs lib homeDir;
    inherit (cfg) harnesses;
  };
  inherit (bridge)
    waitForSecretScript
    discordChannelEnvDirectoryFor
    discordBridgeProcessMatchPatternFor
    discordBridgeCommandFor
    ;

  inherit
    (import ./tools {
      inherit
        pkgs
        lib
        homeDir
        discordChannelEnvDirectoryFor
        ;
    })
    discordToolServersFor
    ;

  updateClaudePluginsMarketplace = pkgs.writeShellScript "update-claude-plugins-marketplace" ''
    export MARKETPLACE_DIR=${lib.escapeShellArg "${homeDir}/.claude/plugins/marketplaces/claude-plugins-official"}
    export GIT_BIN=${pkgs.git}/bin/git
    ${builtins.readFile ./scripts/update-claude-plugins-marketplace.sh}
  '';

  enforceDiscordReplyStopHook = pkgs.writeShellScript "enforce-discord-reply-stop-hook" ''
    exec ${pkgs.python312}/bin/python3 ${./scripts/enforce-discord-reply-stop-hook.py} "$@"
  '';

  injectOneSecretScript = pkgs.writeShellScript "inject-one-discord-bot-token" (
    builtins.readFile ../../scripts/inject-one-secret.sh
  );

  sharedDiscordAccessFile = "${homeDir}/.claude/channels/discord/access.json";

  mergeDiscordChannelAccessCommand = "${pkgs.python312}/bin/python3 ${../../scripts/merge-discord-channel-access.py}";

  discordTransportForAgent =
    agent:
    (discordTransportResolution.resolve agent.channel.discord.transport (
      config.clawde.harnesses.${agent.harness} or null
    )).transport;
in
{
  imports = [ ./hub.nix ];

  options.clawde.agents = lib.mkOption {
    type = lib.types.attrsOf (
      lib.types.submodule {
        options.channel.discord = lib.mkOption {
          type = lib.types.submodule {
            options = {
              botTokenSecretName = lib.mkOption {
                type = lib.types.nullOr lib.types.str;
                default = null;
                description = "Name of the decrypted secret file in ~/.secrets/ that holds the Discord bot token.";
              };
              allowedChannelsSecretName = lib.mkOption {
                type = lib.types.nullOr lib.types.str;
                default = null;
                description = "Name of the decrypted secret file in ~/.secrets/ holding the Discord channel snowflakes this agent is allowed to respond in, merged into the agent's own access.json under groups.";
              };
              transport = lib.mkOption {
                type = lib.types.enum [
                  "auto"
                  "embedded"
                  "sidecar"
                ];
                default = "auto";
                description = "How the Discord channel is carried for this agent. 'auto' embeds when the harness serves discord in-process (claude plugin) and bridges through the sidecar one-shot turn otherwise (codex, opencode). 'embedded' forces the in-process plugin and 'sidecar' forces the bridge; forcing a transport the harness cannot provide fails a build-time assertion. Exactly one Discord client exists per bot token: a sidecar agent never also launches the plugin.";
              };
              tools = lib.mkOption {
                type = lib.types.listOf lib.types.str;
                default = [ ];
                example = [
                  "discord_get_messages"
                  "discord_add_reaction"
                ];
                description = "Discord tools the agent may call while it answers a message, by the names listed at https://github.com/otnc/discord-mcp-cli/blob/main/docs/tools.md. They reach only the channel of that message, or the agent's allowed channels outside a channel turn. Empty gives none. Needs the sidecar transport, and makes the agent's MCP set strict like mcpServers does.";
              };
              sandbox = {
                enable = lib.mkEnableOption "running each sidecar turn in a sandbox that sees only its workspace, its harness's own files and the paths listed here. Its network reaches the internet but no private address and no service of this machine. Needs Linux and the sidecar transport";
                reachableLoopbackPorts = lib.mkOption {
                  type = lib.types.listOf lib.types.port;
                  default = [ ];
                  description = "TCP ports of this machine's 127.0.0.1 a sandboxed turn may connect to.";
                };
                readOnlyPaths = lib.mkOption {
                  type = lib.types.listOf lib.types.str;
                  default = [ ];
                  description = "Absolute paths a sandboxed turn may read besides what its harness needs. List a secret only when a command the agent runs reads it.";
                };
              };
              conversation = lib.mkOption {
                type = lib.types.enum [
                  "agent"
                  "channel"
                ];
                default = "agent";
                description = "What one sidecar conversation covers. 'agent' keeps a single conversation across every channel, thread and direct message, so an instruction given in one place holds in all of them. 'channel' gives each channel, thread and direct message its own, so nothing said in one is remembered in another.";
              };
              concurrentReplies = lib.mkOption {
                type = lib.types.ints.positive;
                default = 2;
                description = "How many channels a sidecar agent answers at the same time when 'conversation' is 'channel'. Messages of one channel are always answered in order, and each running reply is a harness process of its own.";
              };
              showProgress = lib.mkEnableOption "a short line in the channel while a sidecar reply that was asked for by mention or direct message takes long. It names the kind of step, never the command, and is removed when the reply ends";
              sidecarLifetime = lib.mkOption {
                type = lib.types.enum [
                  "agent"
                  "service"
                ];
                default = "agent";
                description = "How long the sidecar bridge stays supervised. 'agent' follows the agent's own run decision: it stops whenever onDemand, launch gates, active hours, or idle teardown keep the wrapper absent. 'service' keeps the bridge connected whenever the agent is declared, so the agent can be woken per message even while its window is dormant.";
              };
            };
          };
          default = { };
          description = "Discord adapter-specific options. Used only when channel.type = 'discord'.";
        };
      }
    );
  };

  config = {
    clawde.channelAdapters.discord = {
      instructions = discordAdapterInstructions;

      instructionsFor =
        agent:
        if discordTransportForAgent agent == "sidecar" then
          discordSidecarAdapterInstructions
          + lib.optionalString (agent.channel.discord.tools != [ ]) discordToolInstructions
        else
          discordAdapterInstructions;

      toolServersFor = discordToolServersFor;

      launchFlags =
        agent:
        lib.optionalString (
          discordTransportForAgent agent == "embedded"
        ) "--channels plugin:discord@claude-plugins-official";

      environmentSetterFor =
        { name, agent }:
        lib.optionalString (discordTransportForAgent agent == "embedded") (
          let
            stateDirectoryAssignment = "DISCORD_STATE_DIR=${lib.escapeShellArg (discordChannelEnvDirectoryFor name)} ";
            tokenFile = lib.escapeShellArg "${secretsDirectory}/${toString agent.channel.discord.botTokenSecretName}";
            hasToken = agent.channel.discord.botTokenSecretName != null;
            waitForTokenPrefix = lib.optionalString hasToken "${waitForSecretScript} ${tokenFile} && ";
            tokenAssignment = lib.optionalString hasToken "DISCORD_BOT_TOKEN=$(cat ${tokenFile}) ";
          in
          "${waitForTokenPrefix}${stateDirectoryAssignment}${tokenAssignment}"
        );

      workspaceSettingsFor =
        { agent, ... }:
        if discordTransportForAgent agent == "embedded" then
          {
            hooks.Stop = [
              {
                hooks = [
                  {
                    type = "command";
                    command = "${enforceDiscordReplyStopHook}";
                  }
                ];
              }
            ];
            enabledPlugins."discord@claude-plugins-official" = true;
          }
        else
          { };

      sidecarProcessSpecificationsFor =
        {
          name,
          agent,
          workspaceDirectory,
          launchConfigPath,
        }:
        [
          {
            name = "${name}-discord";
            command = discordBridgeCommandFor {
              inherit
                name
                agent
                workspaceDirectory
                launchConfigPath
                ;
            };
            process_match_pattern = discordBridgeProcessMatchPatternFor name;
            enabled = discordTransportForAgent agent == "sidecar";
            lifetime = agent.channel.discord.sidecarLifetime;
          }
        ];

      agentActivationScriptFor =
        {
          name,
          agent,
          ...
        }:
        let
          secretInjectionLine =
            if agent.channel.discord.botTokenSecretName != null then
              "${injectOneSecretScript} ${lib.escapeShellArg "${secretsDirectory}/${agent.channel.discord.botTokenSecretName}"} ${lib.escapeShellArg (discordChannelEnvDirectoryFor name)} DISCORD_BOT_TOKEN"
            else
              "";
          channelsSecretFlag =
            lib.optionalString (agent.channel.discord.allowedChannelsSecretName != null)
              " --channels-secret-file ${lib.escapeShellArg "${secretsDirectory}/${agent.channel.discord.allowedChannelsSecretName}"}";
          mergeChannelAccessLine = "${mergeDiscordChannelAccessCommand} --state-directory ${lib.escapeShellArg (discordChannelEnvDirectoryFor name)} --shared-access-file ${lib.escapeShellArg sharedDiscordAccessFile}${channelsSecretFlag}";
        in
        ''
          ${secretInjectionLine}
          ${mergeChannelAccessLine}
        '';
      preActivation = if hasEmbeddedDiscordAgents then "run ${updateClaudePluginsMarketplace}" else null;
    };
  };
}
