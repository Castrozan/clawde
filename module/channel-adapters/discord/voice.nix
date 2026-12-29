{
  lib,
  pkgs,
  secretsDirectory,
  agentInstructionsFile,
  getHarnessFor,
}:
let
  voiceOf = agent: agent.channel.discord.voice;

  speechKeyFileFor = agent: "${secretsDirectory}/${toString (voiceOf agent).speech.keySecretName}";

  speechSettingsFor =
    agent:
    let
      voice = voiceOf agent;
      keyFile = speechKeyFileFor agent;
    in
    if voice.speech.service == "gemini" then
      {
        key_file = keyFile;
        voice = voice.speech.gemini.voice;
        inherit (voice.speech.gemini) model;
      }
    else
      {
        key_file = keyFile;
        voice_identifier = voice.speech.elevenlabs.voiceIdentifier;
        inherit (voice.speech.elevenlabs) model language;
        latency_optimization = voice.speech.elevenlabs.latencyOptimization;
      };

  voiceOptionsRecordFor =
    name: agent:
    let
      voice = voiceOf agent;
    in
    {
      avatar_program = voice.avatarProgram;
      avatar_bot = voice.avatarBot;
      instructions_file = agentInstructionsFile name;
      inherit (voice) model effort names;
      hear_bots = voice.hearBots;
      speech_service = voice.speech.service;
      speech = speechSettingsFor agent;
      filler = {
        inherit (voice.filler) enable phrases chance;
        after_seconds = voice.filler.afterSeconds;
        hearing_seconds = voice.filler.hearingSeconds;
      };
      decision = {
        follow_up_seconds = voice.decision.followUpSeconds;
        short_words = voice.decision.shortWords;
        crowd_people = voice.decision.crowdPeople;
        crowd_window_seconds = voice.decision.crowdWindowSeconds;
        quiet_seconds = voice.decision.quietSeconds;
        minimum_people = voice.decision.minimumPeople;
      };
      quiet_poll_seconds = voice.quietPollSeconds;
      presence_poll_seconds = voice.presencePollSeconds;
      named_answer_gain = voice.namedAnswerGain;
    };

  voiceBridgeFlagFor =
    name: agent:
    lib.optionalString (voiceOf agent).enable "--voice-options ${pkgs.writeText "clawde-discord-voice-${name}.json" (builtins.toJSON (voiceOptionsRecordFor name agent))}";

  withVoiceSection =
    enabled: text:
    let
      openingTag = "<discord-voice>";
      closingTag = "</discord-voice>";
      beforeAndRest = lib.splitString openingTag text;
      afterTheSection = builtins.elemAt (lib.splitString closingTag (builtins.concatStringsSep openingTag (builtins.tail beforeAndRest))) 1;
    in
    if enabled then text else (builtins.head beforeAndRest) + afterTheSection;

  voiceAssertionsFor =
    {
      name,
      agent,
      transport,
    }:
    let
      voice = voiceOf agent;
      harness = getHarnessFor agent;
      prefix = "Agent ${name}: channel.discord.voice";
    in
    lib.optionals voice.enable [
      {
        assertion = transport == "sidecar";
        message = "${prefix}.enable needs the sidecar transport, because the call loop lives in the bridge.";
      }
      {
        assertion = agent.channel.discord.sandbox.enable;
        message = "${prefix}.enable needs channel.discord.sandbox.enable, because friends' words reach the open session and it must be fenced like any turn.";
      }
      {
        assertion = harness != null && harness.buildOpenSessionCommandFor != null;
        message = "${prefix}.enable needs a harness with an app server (buildOpenSessionCommandFor), and '${agent.harness}' has none.";
      }
      {
        assertion = voice.avatarProgram != null && voice.avatarBot != null;
        message = "${prefix}.avatarProgram and avatarBot must both be set, or the bridge cannot join a call.";
      }
      {
        assertion = voice.names != [ ];
        message = "${prefix}.names must name at least one name to answer to.";
      }
      {
        assertion = voice.speech.keySecretName != null;
        message = "${prefix}.speech.keySecretName must name the key file of the ${voice.speech.service} speech service.";
      }
      {
        assertion =
          voice.speech.keySecretName == null
          || !(builtins.elem (speechKeyFileFor agent) agent.channel.discord.sandbox.readOnlyPaths);
        message = "${prefix}.speech.keySecretName names a file the sandboxed turn may read (sandbox.readOnlyPaths). Speech service keys stay outside the sandbox: use another key file or drop that path.";
      }
      {
        assertion = voice.speech.service != "elevenlabs" || voice.speech.elevenlabs.voiceIdentifier != null;
        message = "${prefix}.speech.elevenlabs.voiceIdentifier must be set when the service is elevenlabs.";
      }
      {
        assertion = !voice.filler.enable || voice.filler.phrases != [ ];
        message = "${prefix}.filler.phrases must not be empty while filler.enable is on.";
      }
      {
        assertion = voice.filler.chance >= 0 && voice.filler.chance <= 1;
        message = "${prefix}.filler.chance must lie between 0 and 1.";
      }
    ];
in
{
  inherit
    voiceBridgeFlagFor
    voiceAssertionsFor
    withVoiceSection
    ;
}
