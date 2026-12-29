class HubError(Exception):
    def __init__(self, message: str, detail=None):
        super().__init__(message)
        self.detail = detail
