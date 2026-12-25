"""What became of telling someone something.

Sending a message is one attempt with three possible ends, and the difference
between the last two is what decides whether it may be sent again:

- `delivered`: the other side said it has the message;
- `confirmed_undelivered`: it is certain that it does not. It refused the
  message, or was never reached. Another attempt cannot say it twice;
- `uncertain`: anything else. An answer that did not come is not a refusal.
  Another attempt could say it twice, so there is none.
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional

DELIVERED = "delivered"
UNDELIVERED = "confirmed_undelivered"
UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class Outcome:
    """How one attempt to send a message ended. The reason is one fixed word."""

    state: str
    reason: Optional[str] = None
    receipt: Optional[Dict[str, Any]] = None  # where the message is, when it was delivered
    retry_after: Optional[int] = None         # seconds the other side asked to be left alone for
