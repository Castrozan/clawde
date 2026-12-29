{
  pkgs,
  config,
  lib,
  ...
}:
let
  cfg = config.clawde.discordHub;
  homeDir = config.home.homeDirectory;
  hubStateDirectory = "${homeDir}/.local/state/discord-hub";
  hubSocketDirectory = "${hubStateDirectory}/sockets";
  operatorSocketPath = "${hubSocketDirectory}/operator.sock";
  hubScriptsDirectory = ./scripts;

  hubPythonEnvironment = pkgs.python312.withPackages (pythonPackages: [ pythonPackages.discordpy ]);

  hubConfigFile = pkgs.writeText "discord-hub-config.json" (
    builtins.toJSON {
      owner_id = cfg.ownerId;
      bots = map (bot: {
        inherit (bot) name;
        token_file = "${homeDir}/.secrets/${bot.tokenSecretName}";
      }) cfg.bots;
      state_directory = hubStateDirectory;
      socket_directory = hubSocketDirectory;
      bot_reply_limit = cfg.botReplyLimit;
    }
  );

  hubServiceScript = pkgs.writeShellScript "discord-hub" ''
    export PYTHONPATH=${hubScriptsDirectory}
    exec ${hubPythonEnvironment}/bin/python3 -P -m hub.hub_main --config ${hubConfigFile}
  '';

  discordCommand = pkgs.writeShellScriptBin "discord" ''
    export PYTHONPATH=${hubScriptsDirectory}
    export DISCORD_HUB_OPERATOR_SOCKET="''${DISCORD_HUB_OPERATOR_SOCKET:-${operatorSocketPath}}"
    ${lib.optionalString (cfg.remoteHost != null) ''
      export DISCORD_HUB_HOST="''${DISCORD_HUB_HOST:-${cfg.remoteHost}}"
    ''}
    exec ${pkgs.python312}/bin/python3 -P -m hub.discord_command "$@"
  '';

  commandIsWanted = cfg.enable || cfg.remoteHost != null;
in
{
  options.clawde.discordHub = {
    enable = lib.mkEnableOption "the Discord hub, one service that holds every listed bot's token and lends each bot to a running agent session";
    ownerId = lib.mkOption {
      type = lib.types.nullOr lib.types.int;
      default = null;
      description = "Discord user id of the owner, the one person a seat answers by default.";
    };
    bots = lib.mkOption {
      type = lib.types.listOf (
        lib.types.submodule {
          options = {
            name = lib.mkOption {
              type = lib.types.strMatching "[A-Za-z0-9_-]+";
              description = "Name agents use for this bot in discord commands.";
            };
            tokenSecretName = lib.mkOption {
              type = lib.types.str;
              description = "Name of the decrypted secret file in ~/.secrets/ that holds this bot's token.";
            };
          };
        }
      );
      default = [ ];
      description = "Bots the hub connects.";
    };
    botReplyLimit = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = 20;
      description = "Replies in a row between bots after which delivery pauses until a person writes. 0 means no limit.";
    };
    remoteHost = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Host that runs the hub. On a machine that does not run it, the discord command runs itself there over ssh.";
    };
  };

  config = lib.mkMerge [
    (lib.mkIf commandIsWanted { home.packages = [ discordCommand ]; })
    (lib.mkIf cfg.enable {
      assertions = [
        {
          assertion = cfg.ownerId != null;
          message = "clawde.discordHub.ownerId must be set when the hub is enabled.";
        }
        {
          assertion = cfg.bots != [ ];
          message = "clawde.discordHub.bots must list at least one bot when the hub is enabled.";
        }
        {
          assertion = pkgs.stdenv.hostPlatform.isLinux;
          message = "clawde.discordHub runs as a systemd user service and needs Linux.";
        }
      ];
      systemd.user.services = lib.mkIf pkgs.stdenv.hostPlatform.isLinux {
        discord-hub = {
          Unit.Description = "Discord hub";
          Service = {
            ExecStart = "${hubServiceScript}";
            Restart = "always";
            RestartSec = 5;
          };
          Install.WantedBy = [ "default.target" ];
        };
      };
    })
  ];
}
