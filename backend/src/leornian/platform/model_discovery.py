"""Read provider-declared controls for the exact model on a channel."""

EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
CAPABILITIES = ("tools", "vision", "json_output", "reasoning")


def _object(value):
    return value if isinstance(value, dict) else {}


def _supported(value):
    return value is True or _object(value).get("supported") is True


def _levels(values):
    result = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("effort") or item.get("value")
        if isinstance(item, str):
            level = item.strip().lower()
            if level in EFFORTS and level not in result:
                result.append(level)
    return result


def advertised_capabilities(item):
    """Keep only supported model features. Missing flags use the adapter's defaults."""
    raw = _object(item.get("capabilities"))
    result = {}
    for key, alias in (("tools", "tool_use"), ("vision", "image_input"),
                       ("json_output", "structured_outputs"), ("reasoning", "thinking")):
        value = raw.get(key, raw.get(alias))
        if isinstance(value, dict):
            value = value.get("supported")
        if isinstance(value, bool):
            result[key] = value
    parameters = item.get("supported_parameters")
    if isinstance(parameters, list):
        for key, parameter in (("tools", "tools"), ("json_output", "response_format"),
                               ("reasoning", "reasoning")):
            if parameter in parameters:
                result.setdefault(key, True)
    modalities = item.get(
        "input_modalities", _object(item.get("architecture")).get("input_modalities"),
    )
    if isinstance(modalities, list) and "image" in modalities:
        result.setdefault("vision", True)
    return result


def advertised_efforts(item):
    """None means the provider did not specify levels. An empty list is explicit."""
    capabilities = _object(item.get("capabilities"))
    if advertised_capabilities(item).get("reasoning") is False:
        return []
    thinking = _object(capabilities.get("thinking"))
    disabled = _supported(_object(thinking.get("types")).get("disabled"))
    can_disable = item.get(
        "supports_reasoning_disable", capabilities.get("supports_reasoning_disable"),
    )
    deepseek = item.get("owned_by") == "deepseek" or item.get("id") in (
        "deepseek-flash", "deepseek-v4-pro",
    )

    def levels_with_switch(values):
        levels = _levels(values)
        if can_disable is False:
            return [level for level in levels if level != "none"]
        if (disabled or can_disable is True or (deepseek and levels)) and "none" not in levels:
            levels.insert(0, "none")
        return levels

    for source in (item, capabilities):
        for field in ("supported_reasoning_efforts", "supported_reasoning_levels",
                      "reasoning_efforts"):
            values = source.get(field)
            if isinstance(values, list):
                return levels_with_switch(values)

    values = _object(item.get("effort")).get("supported_levels")
    if isinstance(values, list):
        # DeepSeek lists enabled levels only. Disabling thinking is a separate control.
        return levels_with_switch(values)

    effort = _object(capabilities.get("effort"))
    if effort.get("supported") is False:
        return levels_with_switch([])
    if any(level in effort for level in EFFORTS):
        return levels_with_switch(level for level in EFFORTS if _supported(effort.get(level)))
    if disabled or can_disable is True:
        return ["none"]
    return None


def channel_metadata(source, model):
    discovery = _object(source.get("discovery"))
    if discovery.get("status") == "connected":
        for entry in discovery.get("models") or []:
            if isinstance(entry, dict) and entry.get("id") == model.get("model"):
                return entry
    return {}


def channel_model_enabled(source, model, service="llm"):
    service = "llm" if service == "task" else service
    override = _object(_object(source.get("service_overrides")).get(service))
    if source.get("models_enabled") is False or override.get("enabled") is False:
        return False
    if service == "search":
        return True
    manual = _object(source.get("model_services")).get(model.get("model"))
    if isinstance(manual, list) and service not in manual:
        return False
    discovery = _object(source.get("discovery"))
    selected = discovery.get("selected_model_ids")
    if not isinstance(selected, list) or model.get("model") in selected:
        return True
    # Providers can accept manually entered IDs omitted from the model list.
    return not channel_metadata(source, model)


def unavailable_channel_models(source, service):
    """Keep the same per-model choice for course connections shared by several profiles."""
    discovery = _object(source.get("discovery"))
    excluded = {
        name for name, types in _object(source.get("model_services")).items()
        if isinstance(types, list) and service not in types
    }
    selected = discovery.get("selected_model_ids")
    if discovery.get("status") == "connected" and isinstance(selected, list):
        enabled = set(selected)
        excluded.update(
            item["id"] for item in discovery.get("models") or []
            if isinstance(item, dict) and item.get("id") and item["id"] not in enabled
        )
    return frozenset(excluded)


def automatic_capabilities(source, profile, model):
    if profile.get("managed_by") or profile.get("read_only") or model.get("managed_by"):
        return model
    metadata = channel_metadata(source, model)
    flags = _object(metadata.get("capabilities"))
    supported = {key: flags[key] for key in CAPABILITIES if isinstance(flags.get(key), bool)}
    if not supported and "capabilities" not in model:
        return model
    resolved = dict(model)
    if supported:
        resolved["capabilities"] = supported
    else:
        resolved.pop("capabilities", None)
    return resolved


def channel_efforts(source, model):
    if _object(model.get("capabilities")).get("reasoning") is False:
        return []
    declared = model.get("codex_supported_reasoning_levels")
    if isinstance(declared, list):
        return _levels(declared)
    levels = channel_metadata(source, model).get("supported_reasoning_efforts")
    if isinstance(levels, list):
        return _levels(levels)
    return None
