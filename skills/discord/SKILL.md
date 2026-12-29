---
name: discord
description: Take one of the user's Discord bots and chat, post, react or moderate as it.
---

### Speaking as a bot

`discord --help` lists the commands, and `discord seats` shows who holds each bot. `discord take BOT` makes a free one
yours; `discord free BOT` or the end of your session gives it back. Posting with `say`, `react` or `call` needs no seat.

While you hold a bot, its messages arrive in your session by themselves, so start no listener. Your ordinary reply is
invisible on Discord: answer with `discord reply ID`, or run nothing when no answer is due.

A bot answers only the user until you take it with `--answer everyone`. Widen it when the user wants you to talk with
others, and then keep the user's private things out of what you say.

`discord call METHOD PATH` sends any request of Discord's API, so whatever the bot's role allows you can do: threads,
polls, events, roles, files, history. A refusal from Discord is a missing permission, which only the user can grant.

Voice calls belong to the `avatar` skill.
