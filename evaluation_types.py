"""模型接口与评测器之间的小型数据协议。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelReply:
    content: str | None
    served_model: str | None = None
    usage: dict | None = None


class RequestFailure(Exception):
    def __init__(self, error_type, *, fatal=False):
        super().__init__(error_type)
        self.error_type = error_type
        self.fatal = fatal
