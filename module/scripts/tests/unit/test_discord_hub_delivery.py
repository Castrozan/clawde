import asyncio

from discord_hub_test_support import (
    BOT_NAME,
    CLAUDE_HOLDER,
    OPENCODE_HOLDER,
    REMOTE_HOLDER,
    HubFixture,
    RecordingRunner,
    make_message,
)
from hub.command_runner import CommandResult
from hub.holder_delivery import delivery_argv, delivery_failure
from hub.message_queue import DELIVERED, QueuedMessage


def queued():
    return QueuedMessage(77, BOT_NAME, 5, "general", 100, "lucas", False, "hello there")


def test_the_text_names_bot_channel_author_ids_and_the_reply_command():
    from hub.holder_delivery import delivery_text

    text = delivery_text(queued(), 100)
    for expected in ("alpha", "general", "lucas", "100", "77", "hello there"):
        assert expected in text
    assert 'discord reply --bot alpha 77 "your answer"' in text


def test_claude_and_codex_receive_through_a2a_send():
    argv = delivery_argv(CLAUDE_HOLDER, "text")
    assert argv == ["a2a", "send", "--sender", "discord-hub", "block:one", "text"]


def test_only_a_message_from_someone_else_warns_the_session():
    from hub.holder_delivery import SOMEONE_ELSE_NOTICE, delivery_text

    assert SOMEONE_ELSE_NOTICE not in delivery_text(queued(), 100)
    assert SOMEONE_ELSE_NOTICE in delivery_text(queued(), 999)


def test_opencode_receives_through_its_api():
    argv = delivery_argv(OPENCODE_HOLDER, 'say "hi"')
    assert argv[:4] == ["opencode", "api", "post", "/api/session/ses_abc/prompt"]
    assert argv[4] == "--data"
    assert argv[5] == '{"text": "say \\"hi\\""}'


def test_another_machine_is_reached_over_ssh():
    runner = RecordingRunner()
    assert delivery_failure(REMOTE_HOLDER, "it's text", "chise", runner) is None
    argv = runner.calls[0][0]
    assert argv[:4] == ["ssh", "-o", "BatchMode=yes", "mac"]
    assert argv[4].startswith("a2a send --sender discord-hub block:three ")


def test_a_timeout_counts_as_delivered_and_is_not_sent_twice(tmp_path):
    runner = RecordingRunner(CommandResult(-1, "", "", timed_out=True))
    fixture = HubFixture(tmp_path, runner=runner)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.receive(make_message(1)))
    asyncio.run(fixture.delivery.deliver(BOT_NAME))
    asyncio.run(fixture.delivery.deliver(BOT_NAME))
    assert len(runner.calls) == 1
    assert [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, DELIVERED)
    ] == [1]


def test_a_failed_send_stays_pending_and_says_why(tmp_path, capsys):
    runner = RecordingRunner(CommandResult(1, "", "no such pane"))
    fixture = HubFixture(tmp_path, runner=runner)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.receive(make_message(1)))
    assert [m.message_id for m in fixture.queue.pending(BOT_NAME)] == [1]
    assert "will retry: no such pane" in capsys.readouterr().out
    runner.result = CommandResult(0, "", "")
    asyncio.run(fixture.delivery.deliver(BOT_NAME))
    assert fixture.queue.pending(BOT_NAME) == []
    assert len(runner.calls) == 2


def test_messages_arrive_in_order(tmp_path):
    fixture = HubFixture(tmp_path)
    asyncio.run(fixture.receive(make_message(1)))
    asyncio.run(fixture.receive(make_message(2)))
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.delivery.deliver(BOT_NAME))
    order = [call[0][-1].splitlines()[4] for call in fixture.runner.calls]
    assert order == ["message id: 1", "message id: 2"]
