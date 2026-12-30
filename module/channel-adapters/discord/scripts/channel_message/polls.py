POLL_RESULT_EMBED = "poll_result"


def describe_open_poll(poll) -> str:
    answers = ", ".join(
        f'"{answer.text}" ({answer.vote_count})' for answer in poll.answers
    )
    return f'poll "{poll.question}", answers and votes: {answers}'


def describe_poll_result(embed) -> str:
    fields = {field.name: field.value for field in embed.fields}
    question = fields.get("poll_question_text", "")
    total = fields.get("total_votes", "0")
    winner = fields.get("victor_answer_text")
    if winner is None:
        return f'poll "{question}" closed without a winner, votes: {total}'
    votes = fields.get("victor_answer_votes", "0")
    return f'poll "{question}" closed, "{winner}" won with {votes} of {total} votes'


def describe_polls(message) -> list[str]:
    described = [describe_open_poll(message.poll)] if message.poll else []
    return described + [
        describe_poll_result(embed)
        for embed in message.embeds
        if embed.type == POLL_RESULT_EMBED
    ]
