"""模型接口与评测器之间的小型数据协议。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelReply:
    content: str | None
    served_model: str | None = None
    usage: dict | None = None
    finish_reason: str | None = None
    system_fingerprint: str | None = None
    reasoning_observed: bool | None = None


class RequestFailure(Exception):
    def __init__(self, error_type, *, fatal=False, reply=None):
        super().__init__(error_type)
        self.error_type = error_type
        self.fatal = fatal
        self.reply = reply
