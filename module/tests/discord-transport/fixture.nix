{
  pkgs,
  linuxPkgs,
  lib,
  module,
}:
let
  evaluation = import ./support/evaluation.nix { inherit pkgs lib module; };
  assertionSupport = import ./support/assertion.nix { inherit lib; };
  transportSupport = import ./transport-support.nix {
    inherit lib;
    inherit (assertionSupport) assertion stringify;
  };

  inherit (evaluation)
    evaluatedFor
    discordAgentConfig
    harnessLaunchCommandFor
    oneShotTurnCommandFor
    openSessionCommandFor
    settingsTextFor
    instructionsFor
    sidecarProcessesFor
    ;
  inherit (assertionSupport)
    stringify
    assertion
    assertContains
    assertLacks
    failedAssertionMessagesFor
    ;
  inherit (transportSupport)
    transportAssertion
    satisfiableAssertion
    fakeEmbeddingHarness
    fakeBridgingHarness
    fakePassiveHarness
    ;

  claudeAutoEvaluated = evaluatedFor (discordAgentConfig {
    harness = "claude";
    transport = "auto";
    lifetime = "agent";
  });

  claudeSidecarEvaluated = evaluatedFor (discordAgentConfig {
    harness = "claude";
    transport = "sidecar";
    lifetime = "agent";
  });

  claudeSidecarServiceLifetimeEvaluated = evaluatedFor (discordAgentConfig {
    harness = "claude";
    transport = "sidecar";
    lifetime = "service";
    dailySessionRotation = true;
  });

  claudeSidecarMomentsEvaluated = evaluatedFor (discordAgentConfig {
    harness = "claude";
    transport = "sidecar";
    lifetime = "agent";
    discordOptions = {
      ownerId = "1";
      moments.kinds = [ "whim" ];
      reach.allChannels = true;
    };
  });

  codexSidecarEvaluated = evaluatedFor (discordAgentConfig {
    harness = "codex";
    transport = "auto";
    lifetime = "agent";
  });

  claudeEmbeddedWithMcpEvaluated = evaluatedFor (discordAgentConfig {
    harness = "claude";
    transport = "embedded";
    lifetime = "agent";
    mcpServers = {
      fixture-server = { };
    };
  });

  claudeSidecarWithMcpEvaluated = evaluatedFor (discordAgentConfig {
    harness = "claude";
    transport = "sidecar";
    lifetime = "agent";
    mcpServers = {
      fixture-server = { };
    };
  });

  linuxEvaluation = import ./support/evaluation.nix {
    pkgs = linuxPkgs;
    inherit lib module;
  };
  sandboxedEvaluated = linuxEvaluation.evaluatedFor (discordAgentConfig {
    harness = "codex";
    transport = "sidecar";
    lifetime = "service";
    sandboxEnable = true;
  });
  fixtureHomeDirectory = "/home/fixture-user";
  fixtureWorkspaceDirectory = "${fixtureHomeDirectory}/clawde/fixture-agent";
  sandboxBridge = import ../../channel-adapters/discord/bridge.nix {
    pkgs = linuxPkgs;
    inherit lib;
    homeDir = fixtureHomeDirectory;
    inherit (sandboxedEvaluated.config.clawde) harnesses;
    discordCommand = linuxPkgs.hello;
    voiceBridgeFlagFor = _name: _agent: "";
  };
  voiceFixtureSettings = {
    enable = true;
    avatarProgram = "/fixture/avatar";
    avatarBot = "fixture-bot";
    names = [ "fixture" ];
    speech.keySecretName = "fixture-speech-key";
    speech.elevenlabs.voiceIdentifier = "fixture-voice";
  };
  voiceEvaluatedWith =
    voice:
    linuxEvaluation.evaluatedFor (discordAgentConfig {
      harness = "codex";
      transport = "sidecar";
      lifetime = "service";
      sandboxEnable = true;
      inherit voice;
    });
  voiceOnEvaluated = voiceEvaluatedWith voiceFixtureSettings;
  voiceWithoutAvatarEvaluated = voiceEvaluatedWith (
    voiceFixtureSettings // { avatarProgram = null; }
  );
  voiceReadingTheKeyEvaluated = linuxEvaluation.evaluatedFor (discordAgentConfig {
    harness = "codex";
    transport = "sidecar";
    lifetime = "service";
    sandboxEnable = true;
    voice = voiceFixtureSettings;
    sandboxReadOnlyPaths = [ "${fixtureHomeDirectory}/.secrets/fixture-speech-key" ];
  });
  sandboxSpecificationText = builtins.toJSON (
    sandboxBridge.sandboxSpecificationAttributesFor {
      name = "fixture-agent";
      agent = sandboxedEvaluated.config.clawde.agents.fixture-agent;
      workspaceDirectory = fixtureWorkspaceDirectory;
    }
  );
  activationScriptFor =
    evaluated:
    evaluated.config.clawde.channelAdapters.discord.agentActivationScriptFor {
      name = "fixture-agent";
      agent = evaluated.config.clawde.agents.fixture-agent;
      workspaceDirectory = fixtureWorkspaceDirectory;
      harnessBinary = "fixture";
    };

  claudeAutoSidecarProcess = builtins.head (sidecarProcessesFor claudeAutoEvaluated);
  claudeSidecarProcess = builtins.head (sidecarProcessesFor claudeSidecarEvaluated);
  claudeSidecarMomentsProcess = builtins.head (sidecarProcessesFor claudeSidecarMomentsEvaluated);
  claudeSidecarServiceLifetimeProcess = builtins.head (
    sidecarProcessesFor claudeSidecarServiceLifetimeEvaluated
  );
  codexSidecarProcess = builtins.head (sidecarProcessesFor codexSidecarEvaluated);

  claudeSidecarLaunchCommand = harnessLaunchCommandFor claudeSidecarEvaluated "claude";
  claudeAutoLaunchCommand = harnessLaunchCommandFor claudeAutoEvaluated "claude";
  codexLaunchCommand = harnessLaunchCommandFor codexSidecarEvaluated "codex";
  claudeSidecarOneShotCommand = oneShotTurnCommandFor claudeSidecarEvaluated "claude";
  codexOpenSessionCommand = openSessionCommandFor codexSidecarEvaluated "codex";
in
{
  inherit
    claudeAutoEvaluated
    claudeSidecarEvaluated
    claudeSidecarServiceLifetimeEvaluated
    codexSidecarEvaluated
    claudeEmbeddedWithMcpEvaluated
    claudeSidecarWithMcpEvaluated
    ;

  assertions = [
    (transportAssertion "auto-claude-resolves-embedded" "embedded" "auto" fakeEmbeddingHarness)
    (transportAssertion "auto-codex-resolves-sidecar" "sidecar" "auto" fakeBridgingHarness)
    (transportAssertion "forced-sidecar-on-embedding-harness" "none" "sidecar" fakeEmbeddingHarness)
    (transportAssertion "forced-embedded-on-bridging-harness" "none" "embedded" fakeBridgingHarness)
    (satisfiableAssertion "sidecar-on-passive-harness-unsatisfiable" "false" "sidecar"
      fakePassiveHarness
    )
    (satisfiableAssertion "embedded-on-bridging-harness-unsatisfiable" "false" "embedded"
      fakeBridgingHarness
    )
    (satisfiableAssertion "auto-on-passive-harness-unsatisfiable" "false" "auto" fakePassiveHarness)
    (assertion "embedded-strict-mcp-rejected" "true" (
      stringify (
        lib.any (message: builtins.match ".*mcpServers.*" message != null) (
          failedAssertionMessagesFor claudeEmbeddedWithMcpEvaluated
        )
      )
    ))
    (assertion "sidecar-strict-mcp-permitted" "true" (
      stringify ((failedAssertionMessagesFor claudeSidecarWithMcpEvaluated) == [ ])
    ))
    (assertContains "codex-open-session-starts-the-app-server" "app-server" codexOpenSessionCommand)
    (assertContains "codex-open-session-uses-the-channel-home" "CODEX_HOME=" codexOpenSessionCommand)
    (assertLacks "codex-open-session-takes-no-prompt" "CLAWDE_CHANNEL_PROMPT" codexOpenSessionCommand)
    (assertContains "sidecar-instructions-explain-the-discord-command" "discord call" (
      instructionsFor claudeSidecarEvaluated
    ))
    (assertLacks "voice-off-instructions-hide-the-voice-commands" "discord voice" (
      instructionsFor claudeSidecarEvaluated
    ))
    (assertLacks "voice-off-instructions-leave-no-voice-tags" "discord-voice>" (
      instructionsFor claudeSidecarEvaluated
    ))
    (assertContains "voice-on-instructions-explain-the-voice-commands" "discord voice" (
      instructionsFor voiceOnEvaluated
    ))
    (assertion "voice-on-with-what-it-needs-passes" "true" (
      stringify (failedAssertionMessagesFor voiceOnEvaluated == [ ])
    ))
    (assertion "voice-on-without-the-avatar-fails-loudly" "true" (
      stringify (
        lib.any (message: builtins.match ".*avatarProgram.*" message != null) (
          failedAssertionMessagesFor voiceWithoutAvatarEvaluated
        )
      )
    ))
    (assertion "voice-on-with-a-readable-speech-key-fails-loudly" "true" (
      stringify (
        lib.any (message: builtins.match ".*Speech service keys stay outside.*" message != null) (
          failedAssertionMessagesFor voiceReadingTheKeyEvaluated
        )
      )
    ))
    (assertContains "sidecar-bridge-serves-its-hub-socket" "--hub-socket" claudeSidecarProcess.command)
    (assertContains "sidecar-turns-find-the-hub-socket" "DISCORD_HUB_SOCKET="
      claudeSidecarProcess.command
    )
    (assertLacks "sandbox-specification-holds-no-bot-token-path" "fixture-discord-token"
      sandboxSpecificationText
    )
    (assertLacks "sandbox-specification-holds-no-secrets-directory" "/.secrets"
      sandboxSpecificationText
    )
    (assertContains "sandbox-specification-keeps-the-state-directory-with-the-hub-socket"
      "${fixtureHomeDirectory}/.claude/channels/discord/fixture-agent"
      sandboxSpecificationText
    )
    (assertContains "sandbox-specification-keeps-the-workspace" fixtureWorkspaceDirectory
      sandboxSpecificationText
    )
    (assertLacks "sidecar-activation-does-not-copy-the-token" "fixture-discord-token" (
      activationScriptFor claudeSidecarEvaluated
    ))
    (assertContains "sidecar-activation-removes-an-old-token-copy" "rm -f" (
      activationScriptFor claudeSidecarEvaluated
    ))
    (assertContains "embedded-activation-still-injects-the-token" "fixture-discord-token" (
      activationScriptFor claudeAutoEvaluated
    ))
    (assertion "auto-claude-sidecar-enabled" "false" (stringify claudeAutoSidecarProcess.enabled))
    (assertion "auto-claude-sidecar-lifetime" "agent" claudeAutoSidecarProcess.lifetime)
    (assertContains "auto-claude-keeps-plugin-launch-flags"
      "--channels plugin:discord@claude-plugins-official"
      claudeAutoLaunchCommand
    )
    (assertContains "auto-claude-keeps-token-environment" "DISCORD_BOT_TOKEN" claudeAutoLaunchCommand)
    (assertContains "auto-claude-keeps-plugin-workspace-settings" "discord@claude-plugins-official" (
      settingsTextFor claudeAutoEvaluated
    ))
    (assertContains "auto-claude-keeps-reply-stop-hook" "enforce-discord-reply-stop-hook" (
      settingsTextFor claudeAutoEvaluated
    ))
    (assertContains "auto-claude-instructions-use-reply-tool" "reply tool" (
      instructionsFor claudeAutoEvaluated
    ))
    (assertion "claude-sidecar-enabled" "true" (stringify claudeSidecarProcess.enabled))
    (assertion "claude-sidecar-lifetime" "agent" claudeSidecarProcess.lifetime)
    (assertContains "moments-instructions-hold-the-moments-section" "<discord-moments>" (
      instructionsFor claudeSidecarMomentsEvaluated
    ))
    (assertLacks "instructions-omit-moments-when-off" "<discord-moments>" (
      instructionsFor claudeSidecarEvaluated
    ))
    (assertContains "moments-bridge-gets-its-options-file" "--bridge-options"
      claudeSidecarMomentsProcess.command
    )
    (assertLacks "bridge-without-owner-gets-no-options-file" "--bridge-options"
      claudeSidecarProcess.command
    )
    (assertContains "claude-sidecar-bridge-follows-the-launch-config" "--launch-config"
      claudeSidecarProcess.command
    )
    (assertContains "claude-sidecar-bridge-identifies-the-agent" "--agent-name fixture-agent"
      claudeSidecarProcess.command
    )
    (assertContains "claude-one-shot-command-runs-print-mode" "--print" claudeSidecarOneShotCommand)
    (assertContains "claude-one-shot-command-carries-session-identifier"
      "CLAWDE_CHANNEL_SESSION_IDENTIFIER"
      claudeSidecarOneShotCommand
    )
    (assertContains "claude-one-shot-command-resumes-explicitly" "--resume" claudeSidecarOneShotCommand)
    (assertContains "claude-one-shot-command-starts-fresh-explicitly" "--session-id"
      claudeSidecarOneShotCommand
    )
    (assertContains "claude-one-shot-command-writes-the-reply-file" "CLAWDE_CHANNEL_REPLY_FILE"
      claudeSidecarOneShotCommand
    )
    (assertLacks "claude-sidecar-launch-command-drops-plugin-flags"
      "--channels plugin:discord@claude-plugins-official"
      claudeSidecarLaunchCommand
    )
    (assertLacks "claude-sidecar-launch-command-drops-token-environment" "DISCORD_BOT_TOKEN"
      claudeSidecarLaunchCommand
    )
    (assertLacks "claude-sidecar-drops-plugin-workspace-settings" "enabledPlugins" (
      settingsTextFor claudeSidecarEvaluated
    ))
    (assertContains "claude-sidecar-instructions-use-reply-envelope" "exactly one JSON object" (
      instructionsFor claudeSidecarEvaluated
    ))
    (assertion "service-lifetime-sidecar-lifetime" "service"
      claudeSidecarServiceLifetimeProcess.lifetime
    )
    (assertContains "service-lifetime-sidecar-carries-rotation-flag" "--daily-session-rotation"
      claudeSidecarServiceLifetimeProcess.command
    )
    (assertLacks "agent-lifetime-sidecar-omits-rotation-flag" "--daily-session-rotation"
      claudeSidecarProcess.command
    )
    (assertion "codex-auto-sidecar-enabled" "true" (stringify codexSidecarProcess.enabled))
    (assertion "codex-auto-sidecar-lifetime" "agent" codexSidecarProcess.lifetime)
    (assertLacks "codex-launch-command-drops-plugin-flags"
      "--channels plugin:discord@claude-plugins-official"
      codexLaunchCommand
    )
    (assertContains "embedded-agents-keep-marketplace-preactivation" "run" (
      claudeAutoEvaluated.config.clawde.channelAdapters.discord.preActivation or ""
    ))
    (assertion "sidecar-agents-skip-marketplace-preactivation" "null" (
      stringify (claudeSidecarEvaluated.config.clawde.channelAdapters.discord.preActivation or null)
    ))
    (assertion "all-sidecar-fleet-skips-marketplace-preactivation" "null" (
      stringify (codexSidecarEvaluated.config.clawde.channelAdapters.discord.preActivation or null)
    ))
  ];
}
