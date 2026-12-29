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
  discordSidecarInstructionsText = builtins.readFile ./instructions/discord-runtime-sidecar.md;
  discordMomentsInstructionsMarker = "<discord-moments>";
  discordSidecarInstructionsFor =
    agent:
    if agent.channel.discord.moments.kinds == [ ] then
      builtins.head (lib.splitString discordMomentsInstructionsMarker discordSidecarInstructionsText)
    else
      discordSidecarInstructionsText;

  momentNumberOption =
    default: description:
    lib.mkOption {
      type = lib.types.number;
      inherit default description;
    };

  voiceSupport = import ./voice.nix {
    inherit lib pkgs secretsDirectory;
    agentInstructionsFile =
      (import ../../lib/runtime-locations.nix { inherit homeDir; }).agentInstructionsFile;
    getHarnessFor = agent: cfg.harnesses.${agent.harness} or null;
  };

  discordCommand = import ./discord-command.nix {
    inherit pkgs lib;
    operatorSocketPath = "${homeDir}/.local/state/discord-hub/sockets/operator.sock";
    remoteHost = null;
    machine = null;
  };

  bridge = import ./bridge.nix {
    inherit
      pkgs
      lib
      homeDir
      discordCommand
      ;
    inherit (cfg) harnesses;
    inherit (voiceSupport) voiceBridgeFlagFor;
  };
  inherit (bridge)
    waitForSecretScript
    discordChannelEnvDirectoryFor
    discordBridgeProcessMatchPatternFor
    discordBridgeCommandFor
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
              ownerId = lib.mkOption {
                type = lib.types.nullOr lib.types.str;
                default = null;
                description = "Discord user id of the person who owns this bot. Only this person's messages start turns while the bridge is muted, and only this person may use /mute and /unmute. Needed by reach and by moments.";
              };
              reach = {
                allChannels = lib.mkEnableOption "answering, when addressed by mention or reply, in every channel, voice text chat and thread the bot's role can see in every server it is in, besides the listed channels, and catching up on them after downtime";
                hears = lib.mkOption {
                  type = lib.types.enum [
                    "all"
                    "mentions"
                  ];
                  default = "all";
                  description = "What the bot hears in the channels that reach opens besides the listed ones. 'all' hears every message, as a listed channel does; 'mentions' hears only mentions and replies to the bot. The settings of a listed channel always win for that channel.";
                };
                directMessagesFromAnyone = lib.mkEnableOption "accepting direct messages from anyone who shares a server with the bot, besides the people listed for direct messages";
              };
              moments = {
                kinds = lib.mkOption {
                  type = lib.types.listOf (
                    lib.types.enum [
                      "voice_gathering"
                      "arrival"
                      "lull"
                      "reaction"
                      "event_start"
                      "whim"
                    ]
                  );
                  default = [ ];
                  description = "The moments that may start a turn without a message. Empty turns moments off. Each kind asks the gateway only for the events it needs. 'arrival' needs the server members intent enabled for the application, and stays off with a log line when it is not.";
                };
                gatheringMinimumPeople = momentNumberOption 2 "People who must be in one voice channel for a voice_gathering.";
                gatheringMinutes = momentNumberOption 2 "Minutes those people must stay together before a voice_gathering fires.";
                exchangeMinutes = momentNumberOption 5 "Minutes an exchange with one person stays open after the bot answered them, so that person is heard without a mention.";
                returningAfterDays = momentNumberOption 14 "Days of silence after which writing again counts as an arrival.";
                lullMinimumMessages = momentNumberOption 15 "Messages within the lull window that make a channel lively.";
                lullWindowMinutes = momentNumberOption 20 "Minutes in which the lively messages must fall.";
                lullQuietMinutes = momentNumberOption 10 "Minutes of silence after a lively channel before a lull fires.";
                reactionMaximumAgeMinutes = momentNumberOption 10 "A reaction starts a turn only when the reacted message of the bot is younger than this. Older ones only move energy.";
                whimRecentActivityMinutes = momentNumberOption 60 "A whim fires only when someone in the server wrote within this many minutes.";
                whimDailyLimit = momentNumberOption 3 "Whims per server and local day, at most.";
                whimMinimumGapMinutes = momentNumberOption 45 "Least minutes between the plan of a whim and its time.";
                whimMaximumGapMinutes = momentNumberOption 240 "Most minutes between the plan of a whim and its time.";
                activeHoursStart = momentNumberOption 9 "Local hour, 0 to 24, from which whims may fire.";
                activeHoursEnd = momentNumberOption 23 "Local hour, 0 to 24, at which whims stop.";
                timeZone = lib.mkOption {
                  type = lib.types.str;
                  default = "UTC";
                  description = "IANA time zone of the active hours and of the whim day.";
                };
                energy = {
                  maximum = momentNumberOption 10 "Most energy a server can hold.";
                  wakeThreshold = momentNumberOption 2 "A moment becomes a turn only while the server's energy is at least this.";
                  speakCost = momentNumberOption 2 "Energy spent when a moment makes the bot speak.";
                  ignoredCost = momentNumberOption 2 "Energy spent besides, when nobody replied or reacted to what a moment made the bot say.";
                  replyGain = momentNumberOption 2 "Energy given back by a reply or a reaction to the bot's message.";
                  recoveryPerHour = momentNumberOption 1 "Energy recovered every hour, up to the maximum.";
                  ignoredAfterMinutes = momentNumberOption 30 "Minutes after which an unanswered moment message counts as ignored.";
                };
              };
              voice = lib.mkOption {
                type = lib.types.submodule { options = import ./voice-options.nix { inherit lib; }; };
                default = { };
                description = "Taking part in Discord voice calls through the avatar. Off by default.";
              };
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
    assertions = lib.concatLists [
      (lib.mapAttrsToList (name: agent: {
        assertion =
          agent.channel.discord.ownerId != null
          || (
            agent.channel.discord.moments.kinds == [ ]
            && !agent.channel.discord.reach.allChannels
            && !agent.channel.discord.reach.directMessagesFromAnyone
          );
        message = "clawde.agents.${name}.channel.discord.ownerId must be set when moments or reach are enabled, because the mute needs an owner.";
      }) agentsUsingDiscord)
      (lib.concatLists (
        lib.mapAttrsToList (
          name: agent:
          voiceSupport.voiceAssertionsFor {
            inherit name agent;
            transport = discordTransportForAgent agent;
          }
        ) agentsUsingDiscord
      ))
    ];

    clawde.channelAdapters.discord = {
      instructions = discordAdapterInstructions;

      instructionsFor =
        agent:
        if discordTransportForAgent agent == "sidecar" then
          voiceSupport.withVoiceSection agent.channel.discord.voice.enable (
            discordSidecarInstructionsFor agent
          )
        else
          discordAdapterInstructions;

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
          tokenFileInStateDirectory = "${discordChannelEnvDirectoryFor name}/.env";
          secretInjectionLine =
            if discordTransportForAgent agent == "sidecar" then
              "rm -f ${lib.escapeShellArg tokenFileInStateDirectory}"
            else if agent.channel.discord.botTokenSecretName != null then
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
