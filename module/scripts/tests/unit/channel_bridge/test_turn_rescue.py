import asyncio
import json
import types

from channel_turn import execution

from .discord_bridge_test_support import RecordingChannel, StubMessage, build_client

ANSWER = """printf '{"action":"reply","text":"%s"}' "$CLAWDE_CHANNEL_IDENTIFIER" """
ANSWERING_COMMAND = f'{ANSWER} > "$CLAWDE_CHANNEL_REPLY_FILE"'


def declare_harnesses(tmp_path, commands):
    (tmp_path / "launch-config" / "monster.json").write_text(
        json.dumps(
            {
                "declared_harness": "codex",
                "harness_fallback_chain": ["codex", "claude"],
                "harness_launch_commands": dict.fromkeys(commands, "unused"),
                "harness_one_shot_turn_commands": commands,
            }
        )
    )


def test_a_failed_turn_is_answered_by_the_next_harness(tmp_path, capsys):
    channel = RecordingChannel()
    client, _ = build_client(tmp_path, "exit 3")
    declare_harnesses(
        tmp_path,
        {
            "codex": "printf 'x%.0s' {1..900} >&2; echo 'model is gone' >&2; exit 3",
            "claude": ANSWERING_COMMAND,
        },
    )

    asyncio.run(client.on_message(StubMessage(channel, clean_content="hello")))

    assert channel.sent == [(str(channel.id), None)]
    assert "model is gone" in capsys.readouterr().out


def test_repeated_failures_move_the_channel_off_the_broken_harness(tmp_path):
    channel = RecordingChannel()
    client, _ = build_client(tmp_path, "exit 3")
    attempts = tmp_path / "codex-attempts"
    declare_harnesses(
        tmp_path,
        {"codex": f"echo x >> {attempts}; exit 3", "claude": ANSWERING_COMMAND},
    )

    for _ in range(5):
        asyncio.run(client.on_message(StubMessage(channel, clean_content="hello")))

    assert len(channel.sent) == 5
    assert attempts.read_text().count("x") == 3


def test_a_timed_out_turn_is_not_repeated_on_another_harness(tmp_path, monkeypatch):
    channel = RecordingChannel()
    client, _ = build_client(tmp_path, "exit 3")
    declare_harnesses(tmp_path, {"codex": "sleep 5", "claude": ANSWERING_COMMAND})
    monkeypatch.setattr(execution, "TURN_TIMEOUT_SECONDS", 0.2)

    asyncio.run(client.on_message(StubMessage(channel, clean_content="hello")))

    assert channel.sent == []


def test_the_replied_message_reaches_the_harness(tmp_path):
    channel = RecordingChannel()
    client, _ = build_client(
        tmp_path,
        'python3 -c \'import json, os; print(json.dumps({"action": "reply", '
        '"text": json.loads(os.environ["CLAWDE_CHANNEL_PROMPT"])'
        '["reply_to_message_id"]}))\' > "$CLAWDE_CHANNEL_REPLY_FILE"',
    )
    message = StubMessage(channel, clean_content="what about this")
    message.reference = types.SimpleNamespace(message_id=77)

    asyncio.run(client.on_message(message))

    assert channel.sent == [("77", None)]
