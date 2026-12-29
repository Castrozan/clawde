import pytest
from message_ledger import ANSWERED, RUNNING, MessageLedger


@pytest.fixture
def ledger(tmp_path):
    return MessageLedger(str(tmp_path))


def test_a_message_delivered_twice_is_claimed_once(ledger):
    assert ledger.claim(10, 1)
    assert not ledger.claim(10, 1)


def test_a_message_stays_claimed_after_a_restart(ledger, tmp_path):
    ledger.claim(10, 1)
    ledger.finish(10)
    assert not MessageLedger(str(tmp_path)).claim(10, 1)


def test_a_turn_cut_off_by_a_crash_may_run_once_more(ledger, tmp_path):
    ledger.claim(10, 1)
    ledger.begin_turn(10)
    [message] = MessageLedger(str(tmp_path)).unfinished_messages()
    assert (message.message_id, message.state) == (10, RUNNING)
    assert message.may_run_again
    ledger.begin_turn(10)
    [message] = ledger.unfinished_messages()
    assert not message.may_run_again


def test_an_answer_not_yet_sent_survives_a_restart(ledger, tmp_path):
    ledger.claim(10, 1)
    ledger.begin_turn(10)
    ledger.record_answer(10, "hello")
    [message] = MessageLedger(str(tmp_path)).unfinished_messages()
    assert (message.state, message.reply) == (ANSWERED, "hello")
    ledger.finish(10)
    assert ledger.unfinished_messages() == []


def test_the_cursor_never_moves_backwards(ledger):
    assert ledger.cursor(1) is None
    ledger.advance_cursor(1, 20)
    ledger.advance_cursor(1, 10)
    assert ledger.cursor(1) == 20
