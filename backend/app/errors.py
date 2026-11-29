class DomainError(Exception):
    """A business-rule failure that should become an HTTP error response."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message
