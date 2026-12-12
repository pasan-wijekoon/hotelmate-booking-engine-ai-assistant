import logging
import re
from typing import Any

CARD_PATTERN = re.compile(r"\b(?:\d[ -]*?){13,19}\b")


def mask_card_numbers(value: Any) -> str:
    text = str(value)
    return CARD_PATTERN.sub("[CARD_REDACTED]", text)


class MaskingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_card_numbers(record.msg)
        if record.args:
            record.args = tuple(mask_card_numbers(arg) for arg in record.args)
        return True


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.addFilter(MaskingFilter())
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler],
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # These log full request URLs; the gateway writes its own masked line.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
