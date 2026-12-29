import os

from channel_turn.execution import BOT_TOKEN_ENVIRONMENT_VARIABLE
from channel_turn.open_session import OpenSession
from channel_turn.open_session_types import OpenThreadSpecification
from channel_turn_harness import resolve_open_session_command
from hub.voice_calls import VoiceCalls
from voice.avatar_contract import AvatarVoice
from voice.call.call_records import CallSummaries
from voice.room_gate import MomentsRoomGate
from voice.voice_options import load_voice_options, speech_service_for
from voice.voice_runtime import CALL_THREAD, VoiceRuntime


class VoiceSetupInvalid(Exception):
    pass


def open_session_for(
    options, launch_config_path, workspace_directory, state_directory, sandbox
):
    _harness, command = resolve_open_session_command(launch_config_path)
    if command is None:
        raise VoiceSetupInvalid("the active harness has no open session command")
    scratch_directory = os.path.join(state_directory, "voice-scratch")
    os.makedirs(scratch_directory, exist_ok=True)
    environment = {
        name: value
        for name, value in os.environ.items()
        if name != BOT_TOKEN_ENVIRONMENT_VARIABLE
    }
    session = OpenSession(
        ["bash", "-o", "pipefail", "-c", command],
        workspace_directory,
        environment,
        sandbox,
        scratch_directory,
    )
    with open(options.instructions_file, encoding="utf-8") as instructions_file:
        developer_instructions = instructions_file.read()
    session.register_thread(
        CALL_THREAD,
        OpenThreadSpecification(
            developer_instructions, options.model, workspace_directory
        ),
    )
    return session


def build_voice_calls(
    options_path,
    launch_config_path,
    workspace_directory,
    state_directory,
    sandbox,
    guild_of,
    log,
    mute,
    engine,
    post_to_chat,
):
    options = load_voice_options(options_path)
    session = open_session_for(
        options, launch_config_path, workspace_directory, state_directory, sandbox
    )
    avatar = AvatarVoice(
        options.avatar_program, options.avatar_bot, counts_bots=options.hear_bots
    )
    filler_directory = os.path.join(state_directory, "voice-fillers")
    os.makedirs(filler_directory, exist_ok=True)
    runtime = VoiceRuntime(
        options,
        session,
        avatar,
        speech_service_for(options),
        MomentsRoomGate(mute, engine, options.named_answer_gain),
        CallSummaries(state_directory),
        workspace_directory,
        filler_directory,
        guild_of,
        log,
        post_to_chat,
    )
    return VoiceCalls(avatar, runtime, workspace_directory)
