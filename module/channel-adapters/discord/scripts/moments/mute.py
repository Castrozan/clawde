class Mute:
    def __init__(self, store, owner_id: str, clock):
        self.store = store
        self.owner_id = str(owner_id)
        self.clock = clock

    def is_muted(self) -> bool:
        return self.store.is_muted()

    def set_muted(self, muted: bool) -> None:
        self.store.set_muted(muted, self.clock())

    def silences(self, author_identifier) -> bool:
        return self.is_muted() and str(author_identifier) != self.owner_id

    def is_owner(self, user_identifier) -> bool:
        return str(user_identifier) == self.owner_id
