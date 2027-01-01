"""Ask GLEIF for every legal entity that my companies consolidate (brief, section 6, stage 3).

The owners in Climate TRACE are mostly subsidiaries. Going from each of them up to its parent would
take one call per owner and needs an LEI, which most of them don't have. Going down from my
companies takes about a hundred calls, and the answer also has the names.
"""

from __future__ import annotations

import time
from collections.abc import Callable

URL = "https://api.gleif.org/api/v1/lei-records/{lei}/ultimate-children"
PAGE_SIZE = 200


def fetch_children(
    get: Callable, lei: str, user_agent: str, pause: float = 1.05, retries: int = 5, sleep: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """Every page of children of one parent. `get` is requests.get, or a stand in for the tests.

    GLEIF allows 60 requests per minute. It answers 404 when a company reports no children, which
    is normal. Any other answer has to stop the job, because a missing family would look like owners
    that no longer match.
    """
    url, params, records = URL.format(lei=lei), {"page[size]": PAGE_SIZE, "page[number]": 1}, []
    while url:
        for attempt in range(1, retries + 1):
            sleep(pause)
            response = get(url, params=params, headers={"User-Agent": user_agent}, timeout=60)
            if response.status_code not in (429, 500, 502, 503, 504) or attempt == retries:
                break
            sleep(10 * attempt)
        if response.status_code == 404:
            return records
        response.raise_for_status()
        body = response.json()
        records += body["data"]
        url, params = (body.get("links") or {}).get("next"), None
    return records
