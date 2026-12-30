{ lib }:
let
  number = lib.types.number;
  secondsOption =
    default: description:
    lib.mkOption {
      type = number;
      inherit default description;
    };
  countOption =
    default: description:
    lib.mkOption {
      type = lib.types.ints.positive;
      inherit default description;
    };
in
{
  enable = lib.mkEnableOption "taking part in Discord voice calls: the agent can join a call, hears each person through the avatar's speech recognition, decides by rules when to answer, answers aloud in its own voice and stops when someone speaks over it. Needs the sidecar transport, the sandbox and a harness with an app server";

  avatarProgram = lib.mkOption {
    type = lib.types.nullOr lib.types.str;
    default = null;
    description = "Absolute path of the avatar program, which the bridge (never the sandboxed turn) runs to join, hear and speak in a call.";
  };

  avatarBot = lib.mkOption {
    type = lib.types.nullOr lib.types.str;
    default = null;
    description = "Name of the avatar's Discord bot this agent speaks through, as `avatar discord-voice --bot NAME` knows it.";
  };

  names = lib.mkOption {
    type = lib.types.listOf lib.types.str;
    default = [ ];
    description = "Names and nicknames that, said in a call, make the agent answer. Spell them as speech recognition writes them; accents and case do not matter.";
  };

  model = lib.mkOption {
    type = lib.types.str;
    default = "gpt-6-luna";
    description = "Model the open call session thinks with.";
  };

  effort = lib.mkOption {
    type = lib.types.str;
    default = "low";
    description = "Reasoning effort of every call turn. Low keeps the first words near a second; higher efforts cost seconds the call does not have.";
  };

  speech = {
    service = lib.mkOption {
      type = lib.types.enum [
        "elevenlabs"
        "gemini"
      ];
      default = "elevenlabs";
      description = "Which service turns the agent's sentences into audio. Both stream; the bridge holds the key, the turn never does.";
    };

    keySecretName = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Name of the decrypted secret file in ~/.secrets/ holding the key of the chosen speech service. It must not be readable by the sandboxed turn, so it may not appear in sandbox.readOnlyPaths.";
    };

    elevenlabs = {
      voiceIdentifier = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "ElevenLabs voice identifier. Required when the service is elevenlabs.";
      };
      model = lib.mkOption {
        type = lib.types.str;
        default = "eleven_flash_v2_5";
        description = "ElevenLabs model. A flash model first streams audio in about half a second.";
      };
      language = lib.mkOption {
        type = lib.types.str;
        default = "pt";
        description = "Language code sent with each sentence.";
      };
      latencyOptimization = lib.mkOption {
        type = lib.types.ints.between 0 4;
        default = 3;
        description = "ElevenLabs streaming latency optimisation level, 0 (none) to 4 (most).";
      };
    };

    gemini = {
      voice = lib.mkOption {
        type = lib.types.str;
        default = "Leda";
        description = "Gemini prebuilt voice name.";
      };
      model = lib.mkOption {
        type = lib.types.str;
        default = "gemini-2.5-flash-preview-tts";
        description = "Gemini speech model.";
      };
    };
  };

  hearBots = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = "Whether the agent also hears and answers other bots in the call. Off, a bot's voice is never answered.";
  };

  filler = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Play a short clip in the agent's own voice while a slow answer is on its way.";
    };
    phrases = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [
        "tsc"
        "hmpf"
        "peraí"
      ];
      description = "What each filler clip says. Every clip is made once per voice and reused; the same one never plays twice in a row.";
    };
    chance = lib.mkOption {
      type = number;
      default = 0.5;
      description = "Chance, from 0 to 1, that a slow answer gets a filler at all, so it does not come before every answer.";
    };
    afterSeconds = secondsOption 1.5 "A filler plays only when the answer will take longer than this after the person stopped talking.";
    hearingSeconds = secondsOption 1.3 "Seconds between a person's last word and the heard line reaching the bridge (silence detection plus recognition). Subtracted from afterSeconds so the filler is timed from the last word.";
  };

  decision = {
    followUpSeconds = secondsOption 8 "How long after her own line the person she answered may follow up and be answered again.";
    shortWords = countOption 8 "Soon after her own line, somebody else's line with at most this many words, or any question, may be answered.";
    crowdPeople = countOption 3 "This many people speaking within crowdWindowSeconds keep the agent quiet unless a name is said.";
    crowdWindowSeconds = secondsOption 4 "Window in which crowdPeople people count as a crowd.";
    quietSeconds = secondsOption 2.5 "Silence in the room after which an unprompted line may be considered.";
    minimumPeople = countOption 2 "People that must be in the call before an unprompted line is considered.";
  };

  quietPollSeconds = secondsOption 0.5 "How often the call loop checks whether the room has gone quiet.";
  presencePollSeconds = secondsOption 5 "How often the call loop asks the avatar who is in the call.";
  namedAnswerGain = secondsOption 0.5 "Energy the agent regains each time it answers a call by name, when the moments energy is connected.";
}
