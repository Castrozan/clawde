import json
import os
import time

SECONDS_PER_MINUTE = 60
SUMMARY_LIFETIME_SECONDS = 24 * 3600


class CallNotes:
    def __init__(self, workspace_directory: str, channel_id: int, clock=time.time):
        directory = os.path.join(workspace_directory, "calls")
        os.makedirs(directory, exist_ok=True)
        self.path = os.path.join(directory, f"{channel_id}.jsonl")
        self.clock = clock

    def heard(self, name: str, text: str) -> None:
        self.append({"kind": "heard", "name": name, "text": text})

    def said(self, text: str) -> None:
        self.append({"kind": "said", "text": text})

    def append(self, entry: dict) -> None:
        entry["at"] = round(self.clock(), 1)
        with open(self.path, "a", encoding="utf-8") as notes_file:
            notes_file.write(json.dumps(entry, ensure_ascii=False) + "\n")


class CallSummaries:
    def __init__(self, state_directory: str, clock=time.time):
        self.directory = os.path.join(state_directory, "call-summaries")
        self.clock = clock

    def path_for(self, guild_id: int) -> str:
        return os.path.join(self.directory, f"{guild_id}.json")

    def store(self, guild_id: int, summary: str) -> None:
        if not summary.strip():
            return
        os.makedirs(self.directory, exist_ok=True)
        with open(self.path_for(guild_id), "w", encoding="utf-8") as summary_file:
            json.dump(
                {"summary": summary.strip(), "ended_at": self.clock()},
                summary_file,
                ensure_ascii=False,
            )

    def take_for_next_prompt(self, guild_id: int) -> str | None:
        path = self.path_for(guild_id)
        try:
            with open(path, encoding="utf-8") as summary_file:
                record = json.load(summary_file)
        except (OSError, ValueError):
            return None
        os.remove(path)
        age_seconds = self.clock() - record.get("ended_at", 0)
        if age_seconds >= SUMMARY_LIFETIME_SECONDS or not record.get("summary"):
            return None
        minutes = max(1, round(age_seconds / SECONDS_PER_MINUTE))
        return f"[call, {minutes} min ago: {record['summary']}]"
