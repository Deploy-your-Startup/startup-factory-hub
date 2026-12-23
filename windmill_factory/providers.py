"""Translate the station tool contract at the model-provider boundary."""

import base64
import os

import httpx


def image_blocks(images, protocol):
    from .attachments import image_type

    blocks = []
    for name, data in images.items():
        media = image_type(data) or "image/png"
        encoded = base64.b64encode(data).decode("ascii")
        url = f"data:{media};base64," + encoded
        blocks.append({"type": "input_text" if protocol == "responses" else "text", "text": name})
        if protocol == "anthropic":
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": encoded}})
        elif protocol == "responses":
            blocks.append({"type": "input_image", "image_url": url})
        elif protocol == "codex":
            blocks.append({"type": "image", "url": url})
        else:
            blocks.append({"type": "image_url", "image_url": {"url": url}})
    return blocks


def chat_completion(provider, payload, *, write_workspace=None):
    from windmill_factory.browser_login import authorized

    private = os.environ.get("FACTORY_PRIVATE_CREDENTIALS") == "1"
    if private:
        if (provider.get("protocol") != "openai" or provider.get("base_url") != "http://127.0.0.1:9460/v1"
                or provider.get("api_key") or provider.get("oauth_id")):
            raise ValueError("Use the configured server model without a personal key.")
    else:
        provider = authorized(provider)
    if provider.get("protocol") == "codex":
        from windmill_factory.codex_client import completion

        return completion(provider, payload, write_workspace=write_workspace)
    if provider.get("protocol") == "claude":
        from windmill_factory.claude_client import completion as claude_completion

        return claude_completion(provider, payload)
    if payload.get("review_images"):
        payload = payload.copy()
        protocol = provider.get("protocol")
        images = image_blocks(payload.pop("review_images"), protocol)
        messages = list(payload["messages"])
        index = next(i for i, message in enumerate(messages) if message["role"] == "user")
        text = {"type": "input_text" if protocol == "responses" else "text", "text": messages[index]["content"]}
        messages[index] = {**messages[index], "content": [text, *images]}
        payload["messages"] = messages
    if provider.get("protocol") == "responses":
        return responses_completion(provider, payload)
    anthropic = provider.get("protocol", "openai") == "anthropic"
    headers = {"Content-Type": "application/json"}
    if anthropic:
        headers.update({"x-api-key": provider.get("api_key", ""), "anthropic-version": "2023-06-01"})
        messages, system = [], []
        for message in payload["messages"]:
            if message["role"] == "system":
                system.append(message["content"])
                continue
            if message["role"] == "tool":
                role = "user"
                blocks = [
                    {
                        "type": "tool_result",
                        "tool_use_id": message["tool_call_id"],
                        "content": message["content"],
                    }
                ]
            else:
                role = message["role"]
                blocks = [{"type": "text", "text": message["content"]}] if message.get("content") else []
                if isinstance(message.get("content"), list):
                    blocks = list(message["content"])
                import json

                for call in message.get("tool_calls", []):
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": call["id"],
                            "name": call["function"]["name"],
                            "input": json.loads(call["function"]["arguments"]),
                        }
                    )
            if messages and messages[-1]["role"] == role:
                messages[-1]["content"].extend(blocks)
            else:
                messages.append({"role": role, "content": blocks})
        body = {"model": provider["model"], "max_tokens": 8192, "messages": messages}
        if provider.get("effort"):
            body.update(thinking={"type": "adaptive"}, output_config={"effort": provider["effort"]})
        if system:
            body["system"] = "\n\n".join(system)
        if payload.get("tools"):
            body["tools"] = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"]["description"],
                    "input_schema": t["function"]["parameters"],
                }
                for t in payload["tools"]
            ]
        endpoint = "/messages"
    else:
        if provider.get("api_key"):
            headers["Authorization"] = "Bearer " + provider["api_key"]
        body = {"model": provider["model"], **payload}
        if provider.get("effort"):
            body["reasoning_effort"] = provider["effort"]
        endpoint = "/chat/completions"
    with httpx.Client(timeout=provider.get("timeout", 180), trust_env=not private) as client:
        response = client.post(provider["base_url"].rstrip("/") + endpoint, headers=headers, json=body)
    if response.status_code >= 400:
        raise RuntimeError(
            f"Model provider returned HTTP {response.status_code}. Check the address, key and model."
        )
    result = response.json()
    if anthropic:
        import json

        text = "\n".join(b["text"] for b in result.get("content", []) if b["type"] == "text")
        calls = [
            {
                "id": b["id"],
                "type": "function",
                "function": {"name": b["name"], "arguments": json.dumps(b["input"])},
            }
            for b in result.get("content", [])
            if b["type"] == "tool_use"
        ]
        message = {"role": "assistant", "content": text or None}
        if calls:
            message["tool_calls"] = calls
        return {
            **{k: result[k] for k in ("usage", "model", "total_cost_usd") if k in result},
            "choices": [{"message": message}],
        }
    if not result.get("choices"):
        raise ValueError("The provider does not return a chat completions response.")
    return result


def responses_completion(provider, payload):
    instructions, items = [], []
    for message in payload["messages"]:
        if message["role"] == "system":
            instructions.append(message["content"])
        elif message["role"] == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": message["tool_call_id"],
                    "output": message["content"],
                }
            )
        else:
            if message.get("content"):
                items.append({"role": message["role"], "content": message["content"]})
            for call in message.get("tool_calls", []):
                items.append(
                    {
                        "type": "function_call",
                        "call_id": call["id"],
                        "name": call["function"]["name"],
                        "arguments": call["function"]["arguments"],
                    }
                )
    body = {
        "model": provider["model"],
        "instructions": "\n\n".join(instructions) or "Follow the user request.",
        "input": items,
        "store": False,
        "stream": True,
    }
    if provider.get("effort"):
        body["reasoning"] = {"effort": provider["effort"]}
    if payload.get("tools"):
        body["tools"] = [{"type": "function", **tool["function"]} for tool in payload["tools"]]
    headers = {"Authorization": "Bearer " + provider["api_key"]}
    with httpx.Client(timeout=provider.get("timeout", 180)) as client:
        response = client.post(provider["base_url"].rstrip("/") + "/responses", headers=headers, json=body)
    if response.status_code >= 400:
        raise RuntimeError(
            f"Model connection returned HTTP {response.status_code}. Please check access and model."
        )
    if "text/event-stream" in response.headers.get("content-type", "") or response.text.lstrip().startswith(
        ("data:", "event:")
    ):
        import json

        result = None
        for line in response.text.splitlines():
            if not line.startswith("data: ") or line[6:] == "[DONE]":
                continue
            event = json.loads(line[6:])
            if event.get("type") == "response.completed":
                result = event["response"]
            elif event.get("type") in ("error", "response.failed", "response.incomplete"):
                raise RuntimeError("The model provider could not complete the response.")
        if result is None:
            raise RuntimeError("The model response was interrupted.")
    else:
        result = response.json()
    content, calls = [], []
    for item in result.get("output", []):
        if item["type"] == "message":
            content.extend(part["text"] for part in item.get("content", []) if part["type"] == "output_text")
        elif item["type"] == "function_call":
            calls.append(
                {
                    "id": item["call_id"],
                    "type": "function",
                    "function": {"name": item["name"], "arguments": item["arguments"]},
                }
            )
    if not content and not calls:
        raise RuntimeError("The provider returned no usable response.")
    message = {"role": "assistant", "content": "\n".join(content) or None}
    if calls:
        message["tool_calls"] = calls
    return {
        **{k: result[k] for k in ("usage", "model", "total_cost_usd") if k in result},
        "choices": [{"message": message}],
    }
