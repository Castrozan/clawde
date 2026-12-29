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
      bots = map (
        bot:
        {
          inherit (bot) name;
        }
        // lib.optionalAttrs (bot.tokenSecretName != null) {
          token_file = "${homeDir}/.secrets/${bot.tokenSecretName}";
        }
        // lib.optionalAttrs (bot.socket != null) { inherit (bot) socket; }
      ) cfg.bots;
      state_directory = hubStateDirectory;
      socket_directory = hubSocketDirectory;
      bot_reply_limit = cfg.botReplyLimit;
      inherit (cfg) machine;
    }
  );

  hubServiceScript = pkgs.writeShellScript "discord-hub" ''
    export PYTHONPATH=${hubScriptsDirectory}
    exec ${hubPythonEnvironment}/bin/python3 -P -m hub.hub_main --config ${hubConfigFile}
  '';

  discordCommand = import ./discord-command.nix {
    inherit pkgs lib operatorSocketPath;
    inherit (cfg) remoteHost machine;
  };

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
              type = lib.types.nullOr lib.types.str;
              default = null;
              description = "Name of the decrypted secret file in ~/.secrets/ that holds this bot's token. The hub then runs the bot itself.";
            };
            socket = lib.mkOption {
              type = lib.types.nullOr lib.types.str;
              default = null;
              description = "Unix socket of a bridge that already runs this bot and holds it permanently. The hub then forwards say, reply, react and call to it and holds no token.";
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
    machine = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Name the other machines reach this one by over ssh. The hub delivers a bot's messages to a session here under that name. Null uses the hostname.";
    };

    remoteHost = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Host that runs the hub. On a machine that does not run it, the discord command runs itself there over ssh.";
    };
  };

  config = lib.mkMerge [
    (lib.mkIf commandIsWanted {
      assertions = [
        {
          assertion = cfg.remoteHost == null || cfg.machine != null;
          message = "clawde.discordHub.machine must be set with remoteHost, or the hub cannot deliver messages to this machine.";
        }
      ];
      home.packages = [ discordCommand ];
    })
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
          assertion = lib.all (bot: (bot.tokenSecretName == null) != (bot.socket == null)) cfg.bots;
          message = "Each clawde.discordHub.bots entry needs exactly one of tokenSecretName and socket.";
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
