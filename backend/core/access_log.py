import logging
import re

_SUMMARY_200 = re.compile(
    r'"GET /api/calls/[^"?\s]+/summary HTTP/[^"]+"\s+200(?:\s|$)'
)
_AUDIO_200 = re.compile(
    r'"GET /api/calls/[^"?\s]+/audio HTTP/[^"]+"\s+200(?:\s|$)'
)


class QuietPollingAccessFilter(logging.Filter):
    """Hide successful polling GETs; keep errors and mutating methods."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if _SUMMARY_200.search(message) or _AUDIO_200.search(message):
            return False
        return True


def install_quiet_polling_access_log() -> None:
    logging.getLogger("uvicorn.access").addFilter(QuietPollingAccessFilter())