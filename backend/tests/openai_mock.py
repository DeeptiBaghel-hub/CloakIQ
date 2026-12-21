"""A tiny local server that speaks the OpenAI chat-completions API (structured output and plain text).

It is NOT a language model: it answers from simple rules. Its job is to exercise the real-model code path
(ChatOpenAI, base_url, structured output parsing, retries, the agent loop, streaming) without a key, and to record
every prompt the app sends so tests can prove what the model was (and was not) shown.
"""
import json
import re
import socket
import threading
import time

import uvicorn
from fastapi import FastAPI, Request

_STOP = set("a an and are as at be by can do does for from has have how i in is it its my of on or our that the their "
            "there this to was we what when where which who why will with you your".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 1}


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return " ".join(part.get("text", "") for part in content if isinstance(part, dict))


def build_mock_app(prompts: list[str]) -> FastAPI:
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def completions(request: Request):
        body = await request.json()
        messages = body["messages"]
        prompts.append(json.dumps(messages))  # exactly what the "model" was shown
        human = _text(messages[-1]["content"])
        system = _text(messages[0]["content"])

        schema = None
        if body.get("tools"):
            schema = body["tools"][0]["function"]["name"]
        elif (body.get("response_format") or {}).get("type") == "json_schema":
            schema = body["response_format"]["json_schema"]["name"]

        content, args = None, None
        if schema == "RouteDecision":
            args = {"route": "direct" if re.match(r"\s*(hi|hello|thanks)\b", human, re.I) else "retrieve"}
        elif schema == "DocGrades":
            question = human.split("Passages:")[0]
            passages = re.findall(r"\[(\d+)\] (.*?)(?=\n\n\[\d+\] |\Z)", human.split("Passages:")[1], re.S)
            scored = [(len(_words(question) & _words(text)), int(n)) for n, text in passages]
            args = {"relevant": [n for score, n in sorted(scored, reverse=True) if score >= 2][:2]}
        elif schema == "RewrittenQuery":
            args = {"query": human.split("Original question:")[1].split("\n")[0].strip()}
        elif schema == "Verification":
            args = {"grounded": True, "unsupported_claims": []}
        elif "answer questions for employees" in system:
            docs = re.findall(r'<document id="(\d+)"[^>]*>\n(.*?)\n</document>', human, re.S)
            body_text = docs[0][1].split("\n", 1)[-1].strip() if docs else ""
            sentence = re.split(r"(?<=[.!?])\s", body_text)[0] if body_text else ""
            content = f"{sentence} [{docs[0][0]}]" if docs else "I could not find this in the documents."
        else:
            content = "Hello! I answer questions from your company's documents."

        message: dict = {"role": "assistant", "content": content}
        finish = "stop"
        if args is not None:
            if body.get("tools"):
                message["tool_calls"] = [{"id": "call_1", "type": "function",
                                          "function": {"name": schema, "arguments": json.dumps(args)}}]
                finish = "tool_calls"
            else:
                message["content"] = json.dumps(args)
        return {"id": "chatcmpl-mock", "object": "chat.completion", "created": int(time.time()),
                "model": body.get("model", "mock"),
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}

    return app


class MockOpenAI:
    """Runs the mock on a free local port in a background thread."""

    def __init__(self):
        self.prompts: list[str] = []
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        config = uvicorn.Config(build_mock_app(self.prompts), host="127.0.0.1", port=self.port, log_level="error")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def __enter__(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("mock OpenAI server did not start")

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=5)
