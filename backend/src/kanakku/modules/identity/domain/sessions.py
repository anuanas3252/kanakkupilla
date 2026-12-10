"""Session rules with no I/O (ARCHITECTURE 11.2).

A session stores the class of the browser that opened it, so the owner can tell their
sessions apart in a list. It never stores the `User-Agent` text itself, which can
identify a device and which the client controls.
"""

from typing import Literal

type UserAgentClass = Literal["desktop", "mobile", "other"]


def classify_user_agent(ua: str | None) -> UserAgentClass:
    """`"Mobi"` in the text gives mobile, else `"Mozilla"` gives desktop, else other.

    Mobile browsers also send `Mozilla`, so `Mobi` is tested first. Both markers are
    case-sensitive, as browsers send them.
    """
    if ua is None:
        return "other"
    if "Mobi" in ua:
        return "mobile"
    if "Mozilla" in ua:
        return "desktop"
    return "other"
