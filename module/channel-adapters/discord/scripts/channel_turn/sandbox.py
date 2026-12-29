import json
import os
import shlex
from dataclasses import dataclass

VISIBLE_ENVIRONMENT_VARIABLES = {
    "HOME",
    "LANG",
    "LOCALE_ARCHIVE",
    "LOGNAME",
    "NIX_SSL_CERT_FILE",
    "PATH",
    "SSL_CERT_FILE",
    "TERMINFO_DIRS",
    "TZDIR",
    "USER",
    "DISCORD_HUB_SOCKET",
}
VISIBLE_ENVIRONMENT_PREFIXES = ("CLAWDE_CHANNEL_", "LC_")
SYSTEM_READ_ONLY_PATHS = ("/nix/store", "/etc", "/run/current-system")
OPTIONAL_SYSTEM_READ_ONLY_PATHS = ("/bin", "/usr/bin")
NAME_SERVER_ADDRESS = "169.254.1.53"
PRIVATE_ADDRESS_RANGES = (
    "10.0.0.0/8",
    "100.64.0.0/10",
    "169.254.0.0/16",
    "172.16.0.0/12",
    "192.168.0.0/16",
)
RESOLVER_FILE_NAME = "resolv.conf"


@dataclass(frozen=True)
class TurnNetwork:
    pasta: str
    ip: str
    shell: str
    reachable_loopback_ports: tuple[int, ...]

    def command_prefix(self) -> list[str]:
        ip = shlex.quote(self.ip)
        close_private_ranges = [
            f"{ip} route add unreachable {address_range} metric 1"
            for address_range in PRIVATE_ADDRESS_RANGES
        ]
        script = "\n".join(
            [
                "set -eu",
                f'set -- $({ip} -o route show default) -- "$@"',
                'device=""',
                'while [ "$1" != "--" ]; do',
                '  if [ "$1" = dev ]; then device="$2"; fi',
                "  shift",
                "done",
                "shift",
                *close_private_ranges,
                f'{ip} route add {NAME_SERVER_ADDRESS}/32 dev "$device"',
                'exec "$@"',
            ]
        )
        ports = ",".join(map(str, self.reachable_loopback_ports)) or "none"
        return [
            self.pasta,
            "--config-net",
            "--ipv4-only",
            "--no-map-gw",
            "--dns-forward",
            NAME_SERVER_ADDRESS,
            "--tcp-ports",
            "none",
            "--udp-ports",
            "none",
            "--tcp-ns",
            ports,
            "--udp-ns",
            "none",
            "--quiet",
            "--",
            self.shell,
            "-c",
            script,
            "turn-network",
        ]


@dataclass(frozen=True)
class TurnSandbox:
    executable: str
    home_directory: str
    read_only_paths: tuple[str, ...]
    writable_directories: tuple[str, ...]
    writable_files: tuple[str, ...]
    network: TurnNetwork

    def command_prefix(self, reply_directory: str) -> list[str]:
        for directory in self.writable_directories:
            os.makedirs(directory, exist_ok=True)
        arguments = [
            self.executable,
            "--die-with-parent",
            "--new-session",
            "--unshare-user",
            "--uid",
            str(os.getuid()),
            "--gid",
            str(os.getgid()),
            "--unshare-pid",
            "--unshare-ipc",
            "--unshare-uts",
            "--unshare-cgroup-try",
            "--cap-drop",
            "ALL",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            self.home_directory,
        ]
        for path in SYSTEM_READ_ONLY_PATHS:
            arguments += ["--ro-bind", path, path]
        for path in OPTIONAL_SYSTEM_READ_ONLY_PATHS:
            arguments += ["--ro-bind-try", path, path]
        mounts = [(path, "--ro-bind") for path in self.read_only_paths]
        mounts += [
            (path, "--bind")
            for path in (*self.writable_directories, *self.writable_files)
        ]
        for path, mount in sorted(mounts):
            arguments += [mount, path, path]
        resolver_path = os.path.join(reply_directory, RESOLVER_FILE_NAME)
        with open(resolver_path, "w") as resolver_file:
            resolver_file.write(f"nameserver {NAME_SERVER_ADDRESS}\n")
        return [
            *self.network.command_prefix(),
            *arguments,
            "--ro-bind",
            resolver_path,
            os.path.realpath("/etc/resolv.conf"),
            "--bind",
            reply_directory,
            reply_directory,
            "--",
        ]


def load_turn_sandbox(specification_path: str | None) -> TurnSandbox | None:
    if specification_path is None:
        return None
    with open(specification_path) as specification_file:
        specification = json.load(specification_file)
    return TurnSandbox(
        executable=specification["executable"],
        home_directory=specification["home_directory"],
        read_only_paths=tuple(specification["read_only_paths"]),
        writable_directories=tuple(specification["writable_directories"]),
        writable_files=tuple(specification["writable_files"]),
        network=TurnNetwork(
            pasta=specification["network"]["pasta"],
            ip=specification["network"]["ip"],
            shell=specification["network"]["shell"],
            reachable_loopback_ports=tuple(
                specification["network"]["reachable_loopback_ports"]
            ),
        ),
    )


def environment_visible_to_the_turn(environment: dict[str, str]) -> dict[str, str]:
    return {
        name: value
        for name, value in environment.items()
        if name in VISIBLE_ENVIRONMENT_VARIABLES
        or name.startswith(VISIBLE_ENVIRONMENT_PREFIXES)
    }
