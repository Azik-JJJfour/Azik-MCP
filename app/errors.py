class AzikError(Exception):
    """Claude가 학생에게 그대로 설명할 수 있는 오류. message는 한국어로 쓴다."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
