import hashlib
import hmac
import json
import logging
from urllib.parse import parse_qsl

logger = logging.getLogger(__name__)


def validate_init_data(init_data: str, bot_token: str) -> dict | None:
    """Validate Telegram WebApp initData. Returns parsed data or None if invalid."""
    if not init_data:
        logger.warning("validate_init_data: empty init_data")
        return None

    params = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = params.pop("hash", None)
    if not received_hash:
        logger.warning("validate_init_data: no hash in params, keys=%s", list(params.keys()))
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        logger.warning(
            "validate_init_data: hash mismatch. received=%s computed=%s data_check=%r",
            received_hash[:16], computed_hash[:16], data_check_string[:200],
        )
        return None

    result = dict(params)
    for key in ("user", "receiver", "chat"):
        if key in result:
            try:
                result[key] = json.loads(result[key])
            except Exception:
                pass
    return result
