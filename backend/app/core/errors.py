class DomainError(Exception):
    """Business-rule failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(f"[{code}] {message}")
        self.code, self.message, self.status = code, message, status
