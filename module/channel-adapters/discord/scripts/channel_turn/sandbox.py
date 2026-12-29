import json
import os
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
}
VISIBLE_ENVIRONMENT_PREFIXES = ("CLAWDE_CHANNEL_", "LC_")
SYSTEM_READ_ONLY_PATHS = ("/nix/store", "/etc", "/run/current-system")
OPTIONAL_SYSTEM_READ_ONLY_PATHS = (
    "/bin",
    "/usr/bin",
    "/run/systemd/resolve",
    "/run/wrappers",
)


@dataclass(frozen=True)
class TurnSandbox:
    executable: str
    home_directory: str
    read_only_paths: tuple[str, ...]
    writable_directories: tuple[str, ...]
    writable_files: tuple[str, ...]

    def command_prefix(self, reply_directory: str) -> list[str]:
        for directory in self.writable_directories:
            os.makedirs(directory, exist_ok=True)
        arguments = [
            self.executable,
            "--die-with-parent",
            "--new-session",
            "--unshare-user",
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
        return [*arguments, "--bind", reply_directory, reply_directory, "--"]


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
    )


def environment_visible_to_the_turn(environment: dict[str, str]) -> dict[str, str]:
    return {
        name: value
        for name, value in environment.items()
        if name in VISIBLE_ENVIRONMENT_VARIABLES
        or name.startswith(VISIBLE_ENVIRONMENT_PREFIXES)
    }
