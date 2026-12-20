"""DeepTutor's text embedding adapters without SDK or retry dependencies."""

import math
import re
from urllib.parse import urlsplit

from leornian.vendor.deeptutor.embedding_validation import validate_embedding_batch
from leornian.vendor.deeptutor.model_wire import normalize_azure_base_url

_JINA_DIMENSIONS = {32, 64, 128, 256, 512, 768, 1024}


def gemini_model_id(model):
    value = model.removeprefix("models/")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value) or value in {".", ".."}:
        raise ValueError("invalid Gemini model id")
    return value


def gemini_embedding_endpoint(base, model):
    model_id = gemini_model_id(model)
    suffix = f"/models/{model_id}:batchEmbedContents"
    if base.endswith(":batchEmbedContents"):
        if not base.endswith(suffix):
            raise ValueError("Gemini endpoint does not match the profile model")
        return base
    if not urlsplit(base).path:
        base += "/v1beta"
    return base + suffix


def dashscope_multimodal(model):
    name = model.lower()
    return "multimodal" in name or "vl-embedding" in name or name.endswith("-vl")


def embedding_batch_limit(protocol, model):
    return 5 if protocol == "dashscope" and dashscope_multimodal(model) else 10


def cohere_endpoint(base, operation):
    base = base.removesuffix("/embed").removesuffix("/rerank")
    if not urlsplit(base).path:
        base += "/v2"
    return base + "/" + operation


def embedding_endpoint(config):
    if getattr(config, "endpoint_url", ""):
        return config.endpoint_url
    protocol, base = config.protocol, config.base_url
    if protocol == "dashscope":
        kind = "multimodal-embedding" if dashscope_multimodal(config.model) else "text-embedding"
        return f"{base}/api/v1/services/embeddings/{kind}/{kind}"
    if protocol == "azure_openai":
        return normalize_azure_base_url(base) + "/embeddings"
    if protocol == "cohere_v2":
        return cohere_endpoint(base, "embed")
    if protocol == "gemini_embedding":
        return gemini_embedding_endpoint(base, config.model)
    if protocol == "ollama_embedding":
        return base if base.endswith("/api/embed") else base + "/api/embed"
    if protocol in {"nvidia_embedding", "jina_embedding"} and not urlsplit(base).path:
        base += "/v1"
    return base.removesuffix("/embeddings") + "/embeddings"


def _gemini_payload(model, dimension, texts, query):
    model_id = gemini_model_id(model)
    if model_id.lower().startswith("gemini-embedding-2"):
        prefix = "task: search result | query: " if query else "title: none | text: "
        texts = [prefix + text for text in texts]
        task = {}
    else:
        task = {"taskType": "RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT"}
    return {"requests": [
        {"model": f"models/{model_id}", "content": {"parts": [{"text": text}]},
         "outputDimensionality": dimension, **task}
        for text in texts
    ]}


def embedding_payload(config, texts, text_type):
    protocol, model, dimension = config.protocol, config.model, config.dimensions
    send_dimensions = getattr(config, "send_dimensions", None)
    query = text_type == "query"
    if protocol == "dashscope":
        if dashscope_multimodal(model):
            return {"model": model, "input": {"contents": [{"text": text} for text in texts]},
                    "parameters": {"dimension": dimension, "enable_fusion": False}}
        return {"model": model, "input": {"texts": texts},
                "parameters": {"dimension": dimension, "text_type": text_type}}
    if protocol == "gemini_embedding":
        return _gemini_payload(model, dimension, texts, query)
    if protocol == "cohere_v2":
        return {"model": model, "texts": texts, "embedding_types": ["float"], "truncate": "NONE",
                "input_type": "search_query" if query else "search_document",
                **({"output_dimension": dimension} if model == "embed-v4.0" else {})}
    body = {"model": model, "input": texts}
    if protocol == "ollama_embedding":
        if send_dimensions is True:
            body["dimensions"] = dimension
        return {**body, "truncate": False, "keep_alive": "5m"}
    if protocol == "jina_embedding":
        if send_dimensions is True or (
            send_dimensions is None and model in {"jina-embeddings-v3", "jina-embeddings-v4"}
            and dimension in _JINA_DIMENSIONS
        ):
            body["dimensions"] = dimension
        if model == "jina-embeddings-v3":
            body["task"] = "retrieval.query" if query else "retrieval.passage"
        return body
    if protocol == "nvidia_embedding":
        body.update(input_type="query" if query else "passage", truncate="NONE")
    host = urlsplit(config.base_url).hostname
    if send_dimensions is True or (
        send_dimensions is None
        and (protocol != "azure_openai" and host not in {"api.openai.com", "api.mistral.ai"}
             or model.lower().startswith("text-embedding-3"))
    ):
        body["dimensions"] = dimension
    if host != "api.mistral.ai":
        body["encoding_format"] = "float"
    return body


def embedding_inputs(config, request):
    if config.protocol == "dashscope":
        key = "contents" if dashscope_multimodal(config.model) else "texts"
        return request["input"][key]
    if config.protocol == "gemini_embedding":
        return request["requests"]
    if config.protocol == "cohere_v2":
        return request["texts"]
    return request["input"]


def _indexed_vectors(rows, field, expected):
    indices = [row[field] for row in rows]
    if (len(indices) != expected or any(type(index) is not int for index in indices)
            or set(indices) != set(range(expected))):
        raise ValueError("provider did not return one indexed vector per input")
    return [row["embedding"] for row in sorted(rows, key=lambda row: row[field])]


def embedding_vectors(config, data, expected):
    protocol = config.protocol
    if protocol == "dashscope":
        rows = data["output"]["embeddings"]
        if dashscope_multimodal(config.model) and all("text_index" not in row for row in rows):
            if all("index" in row for row in rows):
                values = _indexed_vectors(rows, "index", expected)
            else:
                values = [row["embedding"] for row in rows]
        else:
            values = _indexed_vectors(rows, "text_index", expected)
    elif protocol == "gemini_embedding":
        values = [row["values"] for row in data["embeddings"]]
    elif protocol in {"cohere_v2", "ollama_embedding"}:
        values = data["embeddings"]
        if protocol == "cohere_v2":
            values = values["float"]
    elif protocol == "nvidia_embedding" and isinstance(data.get("data"), list) and all(
        isinstance(row, list) for row in data["data"]
    ):
        values = data["data"]
    else:
        values = _indexed_vectors(data["data"], "index", expected)
    vectors = validate_embedding_batch(values, expected_count=expected)
    if any(len(vector) != config.dimensions or not any(vector)
           or not math.isfinite(math.hypot(*vector)) for vector in vectors):
        raise ValueError("unexpected embedding dimensions or norm")
    return vectors
