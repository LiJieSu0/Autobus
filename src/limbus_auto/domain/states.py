from enum import Enum


class TerminationReason(str, Enum):
    DEFEAT = "defeat"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"
    USER_STOPPED = "user_stopped"
    USER_TAKEOVER = "user_takeover"
    RESOURCE_SHORT = "resource_short"
    UNSUPPORTED_WINDOW = "unsupported_window"
    COMPLETED = "completed"
