import json

from hub.hub_errors import HubError

RELAY_TIMEOUT_SECONDS = 300


def relay_through_host(host: str, request: dict, run) -> dict:
    result = run(
        ["ssh", "-o", "BatchMode=yes", host, "discord", "relay"],
        RELAY_TIMEOUT_SECONDS,
        json.dumps(request),
    )
    if result.timed_out:
        raise HubError(f"{host} did not answer in time")
    if result.returncode != 0:
        raise HubError(f"ssh to {host} failed: {result.stderr.strip()}")
    try:
        return json.loads(result.stdout)
    except ValueError as failure:
        raise HubError(f"{host} answered something that is not JSON") from failure
