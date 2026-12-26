"""Exchange rates against the US dollar, from ExchangeRate-API's open access
(https://www.exchangerate-api.com, no key; updated once a day). Kept in memory for MAX_AGE; if a
refresh fails, the last rates are served until it works again."""
import json
import logging
import threading
import time
import urllib.request

URL = "https://open.er-api.com/v6/latest/USD"
SOURCE = "https://www.exchangerate-api.com"
MAX_AGE = 3 * 3600  # the source updates daily; this keeps them within a day
RETRY = 300         # after a failed refresh, wait this long before trying again
_cache = {"at": 0.0, "data": None, "tried": 0.0}
_lock = threading.Lock()
log = logging.getLogger(__name__)


def _fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": "rates-client/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = json.loads(r.read())
    if body.get("result") != "success":
        raise ValueError(body.get("error-type") or "no rates")
    return {"base": body["base_code"], "updated": body["time_last_update_utc"],
            "per_usd": body["rates"], "source": SOURCE}


def get(now=None):
    """The latest rates, or None when none could ever be fetched."""
    now = time.time() if now is None else now
    with _lock:
        fresh = _cache["data"] and now - _cache["at"] < MAX_AGE
        if not fresh and now - _cache["tried"] >= RETRY:
            _cache["tried"] = now
            try:
                _cache["data"], _cache["at"] = _fetch(), now
            except (OSError, ValueError, KeyError) as e:
                log.warning("exchange rates: %s", e)
        return _cache["data"]
