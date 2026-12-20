"""Non-language service measurements and the channel price in effect for a call."""

import math
import re

SCALES = {
    "requests": 1_000,
    "tokens": 1_000_000,
    "characters": 1_000,
    "audio_seconds": 60,
    "video_seconds": 1,
    "images": 1,
    "pages": 1,
}


def _number(value):
    return type(value) in (int, float) and 0 <= value <= 1e100


def service_snapshot(source, provider_id, service, model):
    """Copy only public channel identity and complete prices into the receipt."""
    result = {
        "workspace_provider_id": provider_id,
        "workspace_provider_name": str(source.get("name") or "")[:100],
        "service": service,
    }
    rates = source.get("service_rates")
    by_model = rates.get(service) if isinstance(rates, dict) else None
    rate = by_model.get(model) if isinstance(by_model, dict) else None
    if isinstance(rate, dict) and _number(rate.get("price")) and (
        isinstance(rate.get("currency"), str) and re.fullmatch("[A-Z]{3}", rate["currency"])
        and isinstance(rate.get("unit"), str) and rate["unit"] in SCALES
    ):
        result["service_rate"] = {key: rate[key] for key in ("currency", "unit", "price")}
    return result


def service_estimate(rate, quantities):
    if not rate:
        return None
    unit = rate["unit"]
    count = 1 if unit == "requests" else quantities.get(unit)
    if not _number(count):
        return None
    amount = count * rate["price"] / SCALES[unit]
    return amount if math.isfinite(amount) else None
