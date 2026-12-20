"""DeepTutor's API dialects, adapted to Leornian's one-request transport."""

import base64
import json
import re
from urllib.parse import urlsplit, urlunsplit

NATIVE_CHAT = frozenset({"anthropic", "openai_responses", "azure_openai"})
_DASHSCOPE_GLOBAL = {
    "qwen4-max", "qwen3.8-max", "qwen3.7-max", "qwen3.7-plus",
    "qwen3.8-flash", "qwen3.7-flash", "qwen3.6-flash", "kimi-k3",
}
_DASHSCOPE_ASIA = _DASHSCOPE_GLOBAL | {
    "qwen4-35b-a3b", "qwen3.8-2.4t-a95b", "qwen3.8-27b", "qwen3.6-plus", "qwen3.5-plus",
    "qwen-plus", "qwen3.5-flash", "qwen-flash", "qwen3-coder-flash", "qwen3-vl-plus",
    "kimi-k3.1-pro",
}
_DASHSCOPE_CACHE_MODELS = {
    "dashscope.aliyuncs.com": _DASHSCOPE_ASIA | {
        "kimi-k2.5", "kimi-k2.6", "kimi-k2.7-code", "glm-5.1", "qwen-plus-character",
        "qwen-doc-turbo",
    },
    "dashscope-intl.aliyuncs.com": _DASHSCOPE_ASIA,
    "dashscope-us.aliyuncs.com": _DASHSCOPE_GLOBAL,
}
ANTHROPIC_EFFORT_BASED_FAMILIES = (
    "claude-opus-4-7", "claude-opus-4-8", "claude-opus-5", "claude-sonnet-5",
    "claude-haiku-5", "claude-fable-5", "claude-mythos-5",
)
ANTHROPIC_STOP = {
    "tool_use": "tool_calls", "end_turn": "stop", "stop_sequence": "stop",
    "max_tokens": "length", "model_context_window_exceeded": "context_length_exceeded",
    "refusal": "content_filter",
}


def normalize_azure_base_url(base):
    parsed = urlsplit(base)
    path = parsed.path.rstrip("/")
    for suffix in ("/chat/completions", "/completions", "/responses", "/embeddings"):
        path = path.removesuffix(suffix).rstrip("/")
    path = re.sub(r"/deployments/[^/]+", "", path).rstrip("/")
    for surface in ("/openai/v1", "/openai"):
        if path.endswith(surface):
            path = path.removesuffix(surface).rstrip("/")
            break
    return urlunsplit((parsed.scheme, parsed.netloc, f"{path}/openai/v1", "", ""))


def chat_endpoint(protocol, base):
    if protocol == "anthropic":
        if base.endswith("/messages"):
            return base
        return base + ("/messages" if base.endswith("/v1") else "/v1/messages")
    if protocol == "azure_openai":
        return normalize_azure_base_url(base) + "/responses"
    if protocol == "openai_responses":
        return base.removesuffix("/chat/completions").removesuffix("/responses") + "/responses"
    return base.removesuffix("/chat/completions") + "/chat/completions"


def course_channel(protocol, endpoint, model):
    """Use the resolved destination and deployed model, including compatible gateways."""
    host = urlsplit(endpoint).hostname
    family = model.lower().rsplit("/", 1)[-1]
    anthropic = protocol == "anthropic" and endpoint == "https://api.anthropic.com/v1/messages"
    dashscope = (
        protocol in {"dashscope", "chat_completions"}
        and endpoint == f"https://{host}/compatible-mode/v1/chat/completions"
        and model in _DASHSCOPE_CACHE_MODELS.get(host, ())
    )
    native = (
        protocol == "openai_responses"
        and endpoint == "https://api.openai.com/v1/responses"
        and re.fullmatch(r"gpt-5\.4(?:-\d{4}-\d{2}-\d{2})?", model)
    )
    reasoning = "provider_default"
    if protocol == "anthropic":
        reasoning = anthropic_thinking(family)
    elif protocol in {"openai_responses", "azure_openai"} or host == "api.openai.com":
        if is_openai_reasoning(family) or host == "api.deepseek.com":
            reasoning = "reasoning_effort"
    elif protocol == "dashscope" or "/compatible-mode/" in urlsplit(endpoint).path:
        if "instruct" not in family.replace("_", "-").split("-"):
            reasoning = "enable_thinking"
    elif host == "api.deepseek.com":
        reasoning = "thinking"
    elif (host == "generativelanguage.googleapis.com"
          and family.startswith(("gemini-3", "gemini-2.5"))):
        reasoning = "reasoning_effort"
    return {
        "protocol": protocol,
        "tool_mode": "native" if native else "fixed" if anthropic else "grouped",
        "cache": "explicit" if anthropic or dashscope else "prefix",
        "reasoning_control": reasoning,
        "json_output": "prompt" if protocol == "anthropic" else "json_object",
        "ordered_system": (
            protocol == "openai_responses" and host in {"api.openai.com", "api.deepseek.com"}
            or protocol == "azure_openai" and (host or "").endswith((
                ".openai.azure.com", ".services.ai.azure.com",
            ))
        ),
    }


def anthropic_thinking(family):
    if (any(name in family for name in ANTHROPIC_EFFORT_BASED_FAMILIES)
            or family in {"minimax-m3", "minimax-m3.1-flash"}):
        return "adaptive"
    if family.startswith(("claude-3-7", "claude-sonnet-4", "claude-opus-4", "claude-haiku-4")):
        return "budget_tokens"
    return "provider_default"


def provider_headers(protocol, endpoint, secret):
    if protocol == "anthropic":
        return {"x-api-key": secret, "anthropic-version": "2023-06-01"}
    if protocol == "azure_openai":
        return {"api-key": secret}
    if protocol == "gemini_embedding" and urlsplit(endpoint).hostname == (
        "generativelanguage.googleapis.com"
    ):
        return {"x-goog-api-key": secret}
    return {"Authorization": f"Bearer {secret}"} if secret else {}


def _split_tool_id(tool_id):
    call_id, _, item_id = tool_id.partition("|")
    return call_id, item_id


def _responses_input(messages, protocol, *, ordered_system=False, separate_system=False):
    instructions = []
    items = []
    for message in messages:
        role, content = message["role"], message.get("content")
        if role == "system" and (ordered_system and items or separate_system and instructions):
            items.append({"role": "system", "content": content})
        elif role in {"system", "developer"}:
            instructions.append(content)
        elif role == "user":
            blocks = [{"type": "input_text", "text": content}] if isinstance(content, str) else [
                {"type": "input_text", "text": block["text"]} if block["type"] == "text" else
                {"type": "input_image", "image_url": block["image_url"]["url"], "detail": "auto"}
                for block in content if block["type"] in {"text", "image_url"}
            ]
            items.append({"role": "user", "content": blocks})
        elif role == "assistant":
            state = message.get("_provider_state") or {}
            if state.get("protocol") == protocol and state.get("output"):
                items.extend({k: v for k, v in item.items() if k != "status" or v is not None}
                             for item in state["output"])
                continue
            if content:
                items.append({"role": "assistant", "content": content})
            for call in message.get("tool_calls") or []:
                call_id, item_id = _split_tool_id(call["id"])
                function = call["function"]
                items.append({
                    "type": "function_call", "call_id": call_id, "name": function["name"],
                    "arguments": function["arguments"], **({"id": item_id} if item_id else {}),
                })
        elif role == "tool":
            call_id, _ = _split_tool_id(message["tool_call_id"])
            items.append({"type": "function_call_output", "call_id": call_id, "output": content})
    return "\n\n".join(instructions), items


def _responses_tools(tools):
    return [
        {"type": "function", "name": tool["function"]["name"],
         "description": tool["function"].get("description") or "",
         "parameters": tool["function"].get("parameters") or {},
         "strict": tool["function"].get("strict", False)}
        for tool in tools
    ]


def _responses_request(request, protocol):
    instructions, items = _responses_input(
        request["messages"], protocol, ordered_system=request.get("_ordered_system", False),
        separate_system=request.get("_separate_system", False),
    )
    body = {"model": request["model"], "input": items, "max_output_tokens": request["max_tokens"],
            "store": False, "stream": request["stream"]}
    if instructions:
        body["instructions"] = instructions
    if request.get("response_format"):
        fmt = request["response_format"]
        if fmt["type"] == "json_object" and request.get("_json_input"):
            items.insert(0, {"role": "system", "content": "Return a JSON object."})
        body["text"] = {"format": {"type": "json_schema", **fmt["json_schema"]}
                        if fmt["type"] == "json_schema" else fmt}
    thinking = request.get("thinking", {}).get("type")
    model = request["model"].lower().rsplit("/", 1)[-1]
    effort = request.get("reasoning_effort")
    if not effort:
        effort = openai_reasoning_effort(model, thinking)
    if effort:
        body["reasoning"] = {"effort": effort}
    if effort != "none" and (effort or is_openai_reasoning(model)):
        body["include"] = ["reasoning.encrypted_content"]
    if request.get("tools"):
        body["tools"] = _responses_tools(request["tools"])
        if deferred := request.get("_deferred_tools"):
            for tool in body["tools"]:
                if tool["name"] in deferred:
                    tool["defer_loading"] = True
            body["tools"].append({"type": "tool_search"})
        choice = request.get("tool_choice", "auto")
        body["tool_choice"] = ({"type": "function", "name": choice["function"]["name"]}
                               if isinstance(choice, dict) else choice)
    return body


def is_openai_reasoning(model):
    return model.startswith(("gpt-5", "o1", "o3", "o4")) and "-chat" not in model


def openai_reasoning_effort(model, mode):
    if not is_openai_reasoning(model) or "-pro" in model:
        return None
    if mode == "enabled":
        return "medium"
    if mode == "disabled":
        if model.startswith(("gpt-5.1", "gpt-5.2", "gpt-5.3", "gpt-5.4", "gpt-5.5", "gpt-5.6")):
            return "none"
        return "minimal" if model.startswith("gpt-5") else "low"
    return None


def compatible_chat_options(request, base, protocol, thinking):
    """Apply DT's provider-specific thinking fields to a new compatible request."""
    url = urlsplit(base)
    host, model = url.hostname or "", request["model"].lower()
    request.pop("thinking", None)
    request.pop("enable_thinking", None)
    if host == "api.openai.com":
        request["max_completion_tokens"] = request.pop("max_tokens")
        if "reasoning_effort" not in request and (
            effort := openai_reasoning_effort(model, thinking)
        ) is not None:
            request["reasoning_effort"] = effort
    elif host == "generativelanguage.googleapis.com" and thinking == "disabled":
        if any(family in model for family in ("gemini-3", "gemini-2.5")):
            request["reasoning_effort"] = (
                "minimal" if any(family in model for family in ("gemini-3", "gemini-2.5-pro"))
                else "none"
            )
    elif host in {"openrouter.ai", "api.openrouter.ai"} and thinking == "disabled":
        if model != "minimax/minimax-m3.1-flash:free":
            request["reasoning"] = {"effort": "none", "exclude": True}
    elif protocol == "dashscope" or "/compatible-mode/" in url.path or any(
        family in model for family in ("qwen3", "qwen-3", "qwq", "qwen-plus")
    ):
        if thinking and "instruct" not in model.replace("_", "-").split("-"):
            request["enable_thinking"] = thinking == "enabled"
    elif host == "api.deepseek.com" or host.endswith((".volces.com", ".bytepluses.com")) or any(
        family in model for family in ("deepseek-v4", "deepseek-reasoner", "deepseek-r1")
    ):
        if thinking:
            request["thinking"] = {"type": thinking}
    elif "minimax" in host and thinking:
        if model in {"minimax-m3", "minimax-m3.1-flash"}:
            request["thinking"] = {"type": (
                "disabled" if model == "minimax-m3" and thinking == "disabled" else "adaptive"
            )}
        if model != "minimax-m3":
            request["reasoning_split"] = thinking == "enabled" or model == "minimax-m3.1-flash"
    if not any(request.get(field) for field in ("thinking", "enable_thinking", "reasoning_split")):
        request["messages"] = [
            {key: value for key, value in message.items() if key != "reasoning_content"}
            for message in request["messages"]
        ]


def _anthropic_tool_id(value):
    prefix = "dt_encoded_"
    if re.fullmatch(r"[a-zA-Z0-9_-]+", value) and not value.startswith(prefix):
        return value
    return prefix + base64.urlsafe_b64encode(value.encode()).decode("ascii").rstrip("=")


def _anthropic_user_blocks(content):
    if isinstance(content, str):
        return [{"type": "text", "text": content or "(empty)"}]
    result = []
    for block in content:
        if block["type"] == "image_url":
            url = block["image_url"]["url"]
            inline = re.fullmatch(r"data:(image/[\w.+-]+);base64,(.+)", url, re.DOTALL)
            source = (
                {"type": "base64", "media_type": inline[1], "data": inline[2]}
                if inline else {"type": "url", "url": url}
            )
            result.append({"type": "image", "source": source})
        else:
            result.append(block)
    return result


def _anthropic_messages(messages, breakpoints=()):
    system, result = [], []
    native_ids = set()
    for index, message in enumerate(messages):
        role, content = message["role"], message.get("content")
        if role in {"system", "developer"}:
            system.append({"type": "text", "text": content, **(
                {"cache_control": {"type": "ephemeral"}} if index in breakpoints else {}
            )} if breakpoints else content)
            continue
        if role == "tool":
            call_id = message["tool_call_id"]
            blocks = [{"type": "tool_result", "tool_use_id": (
                call_id if call_id in native_ids else _anthropic_tool_id(call_id)
            ), "content": content}]
            role = "user"
        elif role == "assistant":
            state = message.get("_provider_state") or {}
            if state.get("protocol") == "anthropic":
                blocks = [dict(block) for block in state["content"]]
                native_ids.update(block["id"] for block in blocks if block["type"] == "tool_use")
            else:
                blocks = [{"type": "text", "text": content}] if content else []
                for call in message.get("tool_calls") or []:
                    function = call["function"]
                    arguments = json.loads(function["arguments"])
                    blocks.append({"type": "tool_use", "id": _anthropic_tool_id(call["id"]),
                                   "name": function["name"], "input": arguments})
        else:
            blocks = _anthropic_user_blocks(content)
        if index in breakpoints and blocks and blocks[-1]["type"] in {"text", "tool_result"}:
            blocks[-1] = {**blocks[-1], "cache_control": {"type": "ephemeral"}}
        if blocks and result and result[-1]["role"] == role:
            result[-1]["content"].extend(blocks)
        elif blocks:
            result.append({"role": role, "content": blocks})
    return system if breakpoints else "\n\n".join(system), result


def cache_layout(request, protocol, endpoint, *, snapshot, stage):
    """Freeze supported breakpoints separately from replayable course messages."""
    if course_channel(protocol, endpoint, request["model"])["cache"] != "explicit":
        return
    messages = request["messages"]
    if not messages or messages[0]["role"] != "system":
        return
    points = [0]
    if snapshot:
        points.append(1)
        if request.get("tools") and messages[-1]["role"] in {"user", "tool"}:
            points.append(-1)
    elif stage == "item_review.v1" and len(messages) > 1:
        text = messages[1].get("content")
        if isinstance(text, str) and (boundary := text.rfind(',"review_role":')) > 0:
            request["_review_boundary"] = boundary
    else:
        # A planning role follows course evidence when both stages share that window.
        role = next((i for i, m in enumerate(messages[1:], 1) if m["role"] == "system"), None)
        if role and role > 1 and messages[role - 1]["role"] == "user":
            points.append(role - 1)
    request["_cache_points"] = points


def _marked_messages(request, *, dashscope=False):
    messages = list(request["messages"])
    modern = dashscope and request["model"] in {
        "qwen4-max", "qwen4-35b-a3b", "kimi-k3.1-pro", "kimi-k3",
    }
    marker = ({"prompt_cache_breakpoint": {"mode": "explicit"}} if modern
              else {"cache_control": {"type": "ephemeral"}})
    if boundary := request.get("_review_boundary"):
        text = messages[1]["content"]
        messages[1] = {**messages[1], "content": [
            {"type": "text", "text": text[:boundary], **marker},
            {"type": "text", "text": text[boundary:]},
        ]}
    if dashscope:
        for index in request["_cache_points"]:
            message = messages[index]
            if message["role"] in {"system", "user"} and isinstance(message["content"], str):
                messages[index] = {**message, "content": [
                    {"type": "text", "text": message["content"], **marker},
                ]}
    return messages


def _anthropic_request(request):
    source = _marked_messages(request)
    breakpoints = set(request.get("_cache_points", ()))
    if -1 in breakpoints:
        breakpoints.remove(-1)
        breakpoints.add(len(source) - 1)
    if request.get("_snapshot_breakpoints"):
        breakpoints.update((0, 1))
        if request.get("tools") and source[-1]["role"] in {"user", "tool"}:
            breakpoints.add(len(source) - 1)
    system, messages = _anthropic_messages(source, breakpoints)
    model = request["model"].removeprefix("anthropic/")
    body = {"model": model, "messages": messages, "max_tokens": request["max_tokens"],
            "stream": request["stream"]}
    if system:
        body["system"] = system
    mode = request.get("thinking", {}).get("type")
    family = model.lower()
    control = anthropic_thinking(family)
    if family in {"minimax-m3", "minimax-m3.1-flash"}:
        body["thinking"] = {"type": (
            "disabled" if family == "minimax-m3" and mode == "disabled" else "adaptive"
        )}
    elif control == "adaptive" and mode == "enabled":
        body["thinking"] = {"type": "adaptive"}
    elif control == "budget_tokens":
        if mode == "enabled" and body["max_tokens"] >= 2048:
            budget = min(4096, body["max_tokens"] // 2)
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}
    if request.get("tools"):
        body["tools"] = [
            {"name": fn["name"], "input_schema": fn["parameters"],
             **({"description": fn["description"]} if fn.get("description") else {})}
            for tool in request["tools"] for fn in (tool["function"],)
        ]
        if request.get("_cache_points") and len(breakpoints) + bool(
            request.get("_review_boundary")
        ) < 4:
            body["tools"][-1]["cache_control"] = {"type": "ephemeral"}
        choice = request.get("tool_choice", "auto")
        if choice == "none":
            body["tool_choice"] = {"type": "none"}
        elif body.get("thinking", {}).get("type") not in {None, "disabled"}:
            body["tool_choice"] = {"type": "auto"}
        elif isinstance(choice, dict):
            body["tool_choice"] = {"type": "tool", "name": choice["function"]["name"]}
        else:
            body["tool_choice"] = {"type": "any" if choice == "required" else "auto"}
    return body


def chat_payload(protocol, request):
    if protocol == "anthropic":
        return _anthropic_request(request)
    if protocol in NATIVE_CHAT:
        return _responses_request(request, protocol)
    if request.get("_cache_points"):
        body = {k: v for k, v in request.items() if k not in {"_cache_points", "_review_boundary"}}
        body["messages"] = _marked_messages(request, dashscope=True)
        return body
    return request


def _responses_message(protocol, response):
    status = response["status"]
    if status == "completed":
        finish = "stop"
    elif status == "incomplete":
        reason = (response.get("incomplete_details") or {}).get("reason")
        finish = {"content_filter": "content_filter", "max_output_tokens": "length"}.get(
            reason, "incomplete"
        )
    elif status in {"failed", "cancelled"}:
        return {"role": "assistant"}, "provider_error"
    else:
        raise ValueError("not a terminal response")
    message = {"role": "assistant", "content": "", "reasoning_content": None}
    calls, output, summaries = [], [], []
    for item in response["output"]:
        kind = item["type"]
        if kind == "message":
            for block in item["content"]:
                if block["type"] == "output_text":
                    message["content"] += block["text"]
                elif block["type"] == "refusal":
                    message["refusal"] = True
            output.append(item)
        elif kind == "function_call":
            call_id = item["call_id"]
            if not isinstance(call_id, str) or not call_id:
                raise ValueError("missing function call id")
            calls.append(_tool_call(
                f"{call_id}|{item['id']}" if item.get("id") else call_id,
                item["name"], item["arguments"],
            ))
            output.append(item)
        elif kind in {"tool_search_call", "tool_search_output"} and protocol == "openai_responses":
            # Server-side discovery is protocol history. Only function_call requests execution.
            output.append(item)
        elif kind == "reasoning":
            for field, block_type in (("content", "reasoning_text"), ("summary", "summary_text")):
                summaries.extend(
                    block["text"] for block in item.get(field) or []
                    if block["type"] == block_type and isinstance(block.get("text"), str)
                )
            output.append(item)
    if calls:
        message["tool_calls"] = calls
        if finish == "stop":
            finish = "tool_calls"
        if not message.get("refusal"):
            message["_provider_state"] = {"protocol": protocol, "output": output}
    message["reasoning_content"] = "\n".join(summaries) or None
    return message, finish


def _tool_call(call_id, name, arguments):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def _anthropic_message(response):
    finish = ANTHROPIC_STOP.get(response["stop_reason"], response["stop_reason"])
    if not finish:
        raise ValueError("not a terminal response")
    message = {"role": "assistant", "content": "", "reasoning_content": None}
    calls, thinking, replayable = [], [], []
    for block in response["content"]:
        match block["type"]:
            case "text":
                message["content"] += block["text"]
                replayable.append({"type": "text", "text": block["text"]})
            case "tool_use":
                if not isinstance(block["input"], dict):
                    raise ValueError("invalid tool input")
                calls.append(_tool_call(
                    block["id"], block["name"], json.dumps(block["input"], ensure_ascii=False)
                ))
                replayable.append(block)
            case "thinking" if block.get("signature"):
                thinking.append(block)
                replayable.append(block)
            case "redacted_thinking" if block.get("data"):
                thinking.append(block)
                replayable.append(block)
    if thinking:
        message["reasoning_content"] = "\n".join(
            block["thinking"] for block in thinking if block["type"] == "thinking"
        ) or None
    if calls:
        message["tool_calls"] = calls
        message["_provider_state"] = {"protocol": "anthropic", "content": replayable}
    return message, finish


def native_chat_receipt(protocol, response):
    """Normalize a terminal native response without importing a provider SDK."""
    usage = dict(response.get("usage") or {})
    if protocol == "anthropic":
        message, finish = _anthropic_message(response)
        if usage:
            prompt_tokens = sum(usage.get(key, 0) or 0 for key in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
            ))
            usage.update(prompt_tokens=prompt_tokens, completion_tokens=usage["output_tokens"],
                         total_tokens=prompt_tokens + usage["output_tokens"])
    else:
        message, finish = _responses_message(protocol, response)
    return {
        **{key: response[key] for key in ("id", "model") if key in response},
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        **({"usage": usage} if usage else {}),
    }
