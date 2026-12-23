"""What waiting cannot cure: a model that went silent, a certificate that is not trusted, a proxy that wants a sign-in.

The service (or the proxy) was reached, so such a call ends its turn, with its real reason, and no chat starts it again
by itself (the error event says "resume": False). A goal and a scheduled run have nobody there: after a silent model they try
again SILENT_WAITS_S later, and then end too. Resuming by itself is for a service that
could not be reached. It read "Couldn't reach the model" for all of them, and the paid work was started up to 20 times."""
from __future__ import annotations

import re

SILENT_WAITS_S = (300.0, 900.0)      # a goal or a scheduled run after a silent model: two more tries, no more
PROXY_WAITS_S = (1.0, 2.0, 4.0)      # one 407 can be a proxy that hiccups: short tries before it counts

_PROXY = re.compile(r"HTTP 407\b|tunnel connection failed: 407|407 proxy authentication required", re.I)


class Silent(RuntimeError):
    """The model was reached and sent nothing for as long as one call may be silent."""


def cause(raw) -> str:
    """"cert", "proxy" (it wants a sign-in), or "" when waiting may help."""
    from meshpool_harness.core.refusals import is_tls_error
    text = str(raw or "")
    return "proxy" if _PROXY.search(text) else "cert" if is_tls_error(text) or text.startswith("tls") else ""


def sentence(exc, **where) -> str:
    """The error for the person: the reason first. "" when the failure is not one of these. where: host, model, key."""
    from meshpool_harness.core import errtext as ET
    if isinstance(exc, Silent):
        return (f"The model is not answering: nothing came back for {exc.args[1]}. Everything done so far is kept. Press Try "
                "again, or switch to another model.")
    kind = cause(exc)
    return ET.explain("HTTP 407: " if kind == "proxy" else "HTTP 0: certificate verify failed", **where) if kind else ""
