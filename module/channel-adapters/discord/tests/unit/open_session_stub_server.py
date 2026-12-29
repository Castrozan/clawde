import json
import sys

log_path = sys.argv[1]
counter = 0


def log(entry):
    with open(log_path, "a") as log_file:
        log_file.write(json.dumps(entry) + "\n")


def send(message):
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def complete(thread_id, turn_id, status):
    send(
        {
            "method": "turn/completed",
            "params": {
                "threadId": thread_id,
                "turn": {"id": turn_id, "status": status},
            },
        }
    )


def delta(thread_id, turn_id, text):
    send(
        {
            "method": "item/agentMessage/delta",
            "params": {
                "threadId": thread_id,
                "turnId": turn_id,
                "itemId": "item",
                "delta": text,
            },
        }
    )


pending_turn = None
for line in sys.stdin:
    message = json.loads(line)
    method = message.get("method")
    params = message.get("params") or {}
    log({"method": method, "params": params})
    if method == "initialize":
        send({"id": message["id"], "result": {}})
    elif method == "thread/start":
        counter += 1
        send({"id": message["id"], "result": {"thread": {"id": f"thread-{counter}"}}})
    elif method == "thread/resume":
        send({"id": message["id"], "result": {"thread": {"id": params["threadId"]}}})
    elif method == "turn/start":
        counter += 1
        turn_id = f"turn-{counter}"
        text = params["input"][0]["text"]
        send({"id": message["id"], "result": {"turn": {"id": turn_id}}})
        if text == "DIE":
            sys.exit(1)
        delta(params["threadId"], turn_id, "ola ")
        if text == "SLOW":
            pending_turn = (params["threadId"], turn_id)
            continue
        delta(params["threadId"], turn_id, "mundo")
        complete(params["threadId"], turn_id, "completed")
    elif method == "turn/interrupt":
        send({"id": message["id"], "result": {}})
        if pending_turn is not None:
            complete(pending_turn[0], pending_turn[1], "interrupted")
            pending_turn = None
