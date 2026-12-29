import asyncio
import types

from .discord_bridge_test_support import RecordingChannel, StubMessage, build_client

OFFER = (
    'case "$CLAWDE_CHANNEL_PROMPT" in *Pizza*) '
    'printf \'{"action":"reply","text":"pizza it is","buttons":[]}\';; '
    '*) printf \'{"action":"reply","text":"which?","buttons":["Pizza","Sushi"]}\';; '
    'esac > "$CLAWDE_CHANNEL_REPLY_FILE"'
)


class ViewingChannel(RecordingChannel):
    def __init__(self):
        super().__init__()
        self.views = []

    async def send(self, content, files=None, view=None):
        await super().send(content, files)
        self.views.append(view)


class Click:
    def __init__(self, channel, view, position, user_identifier):
        self.id = 5000 + position
        self.type = "component"
        self.data = {"custom_id": f"clawde-choice:{position}"}
        self.channel = channel
        self.guild = object()
        self.user = types.SimpleNamespace(id=user_identifier, bot=False)
        self.message = StubMessage(channel)
        self.message.components = [view]
        self.response = self
        self.edited_view = None
        self.refusals = []

    async def edit_message(self, view):
        self.edited_view = view

    async def send_message(self, content, ephemeral):
        self.refusals.append(content)


def client_offering_choices(tmp_path):
    channel = ViewingChannel()
    client, _ = build_client(tmp_path, OFFER)
    asyncio.run(client.on_message(StubMessage(channel, clean_content="hungry")))
    return client, channel


def test_a_click_is_answered_as_the_next_message(tmp_path):
    client, channel = client_offering_choices(tmp_path)
    assert [button.label for button in channel.views[0].children] == ["Pizza", "Sushi"]
    click = Click(channel, channel.views[0], 0, 7)
    asyncio.run(client.on_interaction(click))
    assert [content for content, _ in channel.sent] == ["which?", "pizza it is"]
    assert all(button.disabled for button in click.edited_view.children)


def test_a_click_from_someone_not_allowed_starts_no_reply(tmp_path):
    client, channel = client_offering_choices(tmp_path)
    client.access_document_reader = lambda: {
        "groups": {str(channel.id): {"allowFrom": ["8"]}}
    }
    click = Click(channel, channel.views[0], 0, 7)
    asyncio.run(client.on_interaction(click))
    assert click.refusals and len(channel.sent) == 1


def test_a_long_reply_carries_its_buttons_on_the_last_message(tmp_path):
    channel = ViewingChannel()
    client, _ = build_client(tmp_path, "true")
    message = StubMessage(channel, clean_content="hello")
    client.ledger.claim(message.id, channel.id)
    asyncio.run(client.deliver_answer(message, "a" * 4500, ("Yes",)))
    assert [view is not None for view in channel.views] == [False, False, True]
