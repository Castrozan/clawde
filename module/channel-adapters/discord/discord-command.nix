{
  pkgs,
  lib,
  operatorSocketPath,
  remoteHost,
  machine,
}:
pkgs.writeShellScriptBin "discord" ''
  export PYTHONPATH=${./scripts}
  export DISCORD_HUB_OPERATOR_SOCKET="''${DISCORD_HUB_OPERATOR_SOCKET:-${operatorSocketPath}}"
  ${lib.optionalString (remoteHost != null) ''
    export DISCORD_HUB_HOST="''${DISCORD_HUB_HOST:-${remoteHost}}"
  ''}
  ${lib.optionalString (machine != null) ''
    export DISCORD_MACHINE="''${DISCORD_MACHINE:-${machine}}"
  ''}
  exec ${pkgs.python312}/bin/python3 -P -m hub.discord_command "$@"
''
