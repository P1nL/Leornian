"""Collect provider SSE into the same durable receipt used by non-streaming calls."""

import codecs
import json
import logging

from leornian.vendor.deeptutor.model_wire import native_chat_receipt

logger = logging.getLogger(__name__)


class CompletionStream:
    def __init__(self, progress=None, thinking=None, observe_id=None, on_output=None):
        self.decoder = codecs.getincrementaldecoder("utf-8")()
        self.buffer = ""
        self.message = {"role": "assistant", "content": None}
        self.tools = {}
        self.finish_reason = None
        self.usage = None
        self.done = False
        self.complete = False
        self.stage = "chat_stream"
        self.progress = progress
        self.thinking = thinking
        self.phase = None
        self.metadata = {}
        self.observe_id = observe_id
        self.observed_id = None
        self.on_output = on_output

    def feed(self, chunk):
        self.buffer += self.decoder.decode(chunk)
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            line = line.rstrip("\r")
            if self.done:
                if not line:
                    self.complete = bool(self.finish_reason)
                    self.stage = "chat_complete" if self.complete else "chat_missing_finish"
                    return
                if line.startswith("data:"):
                    raise ValueError("conflicting completion trailer")
                continue
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                self.done = True
                if self.thinking:
                    self.thinking.finish()
                continue
            if not data:
                continue
            event = json.loads(data)
            if self.observe_id and self.observed_id != "" and isinstance(event.get("id"), str):
                from leornian.agent_runtime.usage_view import completion_id

                current = completion_id(event["id"])
                if current and current != self.observed_id:
                    self.observed_id = "" if self.observed_id else current
                    self.observe_id(self.observed_id)
            for key in ("id", "model", "created"):
                if key in event:
                    self.metadata[key] = event[key]
            if event.get("usage"):
                self.usage = event["usage"]
                self.stage = "chat_usage"
            for choice in event.get("choices", []):
                if choice.get("index", 0) != 0:
                    continue
                delta = choice.get("delta", {})
                for key in ("content", "reasoning_content"):
                    value = delta.get(key)
                    if isinstance(value, str):
                        self.message[key] = (self.message.get(key) or "") + value
                        self.notify_delta(value, reasoning=key == "reasoning_content")
                for tool in delta.get("tool_calls") or []:
                    self.observe_output(tool.get("function", {}).get("arguments"))
                    target = self.tools.setdefault(tool["index"], {
                        "id": "", "type": "function", "function": {"name": "", "arguments": ""},
                    })
                    if tool.get("id"):
                        target["id"] += tool["id"]
                    for key in ("name", "arguments"):
                        target["function"][key] += tool.get("function", {}).get(key) or ""
                if choice.get("finish_reason"):
                    self.finish_reason = choice["finish_reason"]
                    self.stage = "chat_finish"
                    for key in ("annotations", "server_tool_calls"):
                        if key in delta:
                            self.message[key] = delta[key]

    def observe_output(self, value):
        if value and self.on_output:
            self.on_output()

    def notify_delta(self, value, *, reasoning, streamed=True):
        if streamed:
            self.observe_output(value)
        if self.thinking:
            if reasoning:
                self.thinking.feed(value)
            elif value:
                self.thinking.finish()
        phase = "thinking" if reasoning else "composing"
        if value and self.phase != phase:
            self.phase = phase
            if self.progress:
                try:
                    self.progress(phase)
                except Exception:
                    logger.warning("Model progress notification failed.", exc_info=True)

    def body(self):
        if not self.done or not self.finish_reason:
            raise ValueError("incomplete_completion_stream")
        if self.tools:
            self.message["tool_calls"] = [self.tools[key] for key in sorted(self.tools)]
        return json.dumps({
            **self.metadata,
            "choices": [{"index": 0, "message": self.message, "finish_reason": self.finish_reason}],
            **({"usage": self.usage} if self.usage else {}),
        }, ensure_ascii=False)


class NativeCompletionStream:
    """Read a complete Responses or Messages stream into a course receipt."""

    def __init__(self, protocol, observer):
        self.protocol = protocol
        self.observer = observer
        self.decoder = codecs.getincrementaldecoder("utf-8")()
        self.buffer = ""
        self.data = []
        self.terminal = None
        self.stage = "native_stream"
        self.reasoning = []
        self.message = None
        self.open_blocks = set()
        self.tool_input = {}

    @property
    def complete(self):
        return self.terminal is not None

    def feed(self, chunk):
        self.buffer += self.decoder.decode(chunk)
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self._line(line.rstrip("\r"))

    def _line(self, line):
        if line.startswith("data:"):
            self.data.append(line[5:].lstrip(" "))
        elif not line and self.data:
            payload = "\n".join(self.data)
            self.data.clear()
            if payload == "[DONE]" or self.terminal is not None:
                return
            event = json.loads(payload)
            kind = event["type"]
            if kind == "error":
                self.terminal = {"error": {"code": "native_provider_error"}}
            elif self.protocol == "anthropic":
                self._anthropic(kind, event)
            else:
                self._responses(kind, event)
            if self.complete:
                self.stage = "native_terminal"
            elif kind in {
                "response.created", "response.in_progress", "response.output_item.added",
                "response.output_text.delta", "response.output_text.done",
                "response.function_call_arguments.delta", "response.function_call_arguments.done",
                "response.reasoning_summary_text.delta", "response.reasoning_text.delta",
                "response.output_item.done", "message_start", "content_block_start",
                "content_block_delta", "content_block_stop", "message_delta",
            }:
                self.stage = kind

    def _responses(self, kind, event):
        if kind == "response.output_text.delta":
            self.observer.notify_delta(event["delta"], reasoning=False)
        elif kind == "response.function_call_arguments.delta":
            self.observer.observe_output(event["delta"])
        elif kind in {"response.reasoning_summary_text.delta", "response.reasoning_text.delta"}:
            text = event["delta"]
            if text:
                self.reasoning.append(text)
                self.observer.notify_delta(text, reasoning=True)
        elif kind in {"response.completed", "response.incomplete", "response.failed"}:
            response = event["response"]
            if response["status"] != kind.removeprefix("response."):
                raise ValueError("conflicting response status")
            self.terminal = native_chat_receipt(self.protocol, response)
            choices = self.terminal.get("choices", [])
            if choices:
                message = choices[0]["message"]
                final = message.get("reasoning_content")
                streamed = "".join(self.reasoning)
                if final and final.startswith(streamed):
                    self.observer.notify_delta(
                        final[len(streamed):], reasoning=True, streamed=False,
                    )
                elif streamed and not final:
                    message["reasoning_content"] = streamed

    def _anthropic(self, kind, event):
        if kind == "ping":
            return
        if kind == "message_start":
            if self.message is not None:
                raise ValueError("duplicate message_start")
            self.message = {**event["message"], "content": []}
            return
        if self.message is None:
            raise ValueError("missing message_start")
        blocks = self.message["content"]
        if kind == "content_block_start":
            index = event["index"]
            if index != len(blocks):
                raise ValueError("unexpected block index")
            blocks.append(dict(event["content_block"]))
            self.open_blocks.add(index)
        elif kind in {"content_block_delta", "content_block_stop"}:
            index = event["index"]
            if index not in self.open_blocks:
                raise ValueError("content block not open")
            block = blocks[index]
            if kind == "content_block_stop":
                if index in self.tool_input:
                    block["input"] = json.loads(self.tool_input.pop(index))
                self.open_blocks.remove(index)
            else:
                delta = event["delta"]
                match delta["type"], block["type"]:
                    case "input_json_delta", "tool_use":
                        self.observer.observe_output(delta["partial_json"])
                        self.tool_input[index] = (
                            self.tool_input.get(index, "") + delta["partial_json"]
                        )
                    case ("thinking_delta", "thinking") | ("text_delta", "text"):
                        field = block["type"]
                        block[field] = block.get(field, "") + delta[field]
                        self.observer.notify_delta(delta[field], reasoning=field == "thinking")
                    case "signature_delta", "thinking":
                        block["signature"] = block.get("signature", "") + delta["signature"]
        elif kind == "message_delta":
            self.message.update(stop_reason=event["delta"]["stop_reason"])
            self.message["usage"] = {
                **(self.message.get("usage") or {}), **(event.get("usage") or {})
            }
        elif kind == "message_stop":
            if self.open_blocks:
                raise ValueError("message stopped with an open content block")
            self.terminal = native_chat_receipt(self.protocol, self.message)

    def body(self):
        self.buffer += self.decoder.decode(b"", final=True)
        if self.buffer:
            self._line(self.buffer.rstrip("\r"))
        self._line("")
        if self.terminal is None:
            raise ValueError("incomplete native completion stream")
        if self.observer.thinking:
            self.observer.thinking.finish()
        return json.dumps(self.terminal, ensure_ascii=False)
