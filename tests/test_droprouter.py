import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from dify_plugin import DifyPluginEnv
from dify_plugin.core.plugin_registration import PluginRegistration
from dify_plugin.entities.model import ModelPropertyKey
from dify_plugin.entities.model.message import UserPromptMessage
from dify_plugin.errors.model import CredentialsValidateFailedError, InvokeError

from models import catalog
from models.llm import llm as llm_module

KEY = {"api_key": "good"}
ASK = [UserPromptMessage(content="Say pong")]


def row(name, price_in, price_out, backup_out=None):
    return {
        "id": name,
        "type": "chat",
        "context_length": 128000,
        "pricing": {"input_per_million": price_in, "output_per_million": price_out},
        "fallback_pricing": {"input_per_million": price_in, "output_per_million": backup_out or price_out},
        "capabilities": {"tools": True, "max_output_tokens": 64000},
    }


@pytest.fixture
def server(monkeypatch):
    state = {"calls": [], "status": {}}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, status, body, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

        def do_GET(self):
            if self.path == "/v1/models":
                rows = [row("costly", 10, 50), row("cheap", 0.1, 0.5), row("backup-price", 0.1, 0.5, 50)]
                self.reply(200, {"data": [*rows, {"id": "a-picture", "type": "image"}]})
            elif self.path == "/v1/key/status":
                self.reply(200 if self.headers["Authorization"] == "Bearer good" else 401, {})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["calls"].append(body)
            status = state["status"].get(body["model"], 200)
            if status != 200:
                return self.reply(status, {"error": {"message": "no"}})
            usage = {"prompt_tokens": 1000, "completion_tokens": 1000, "total_tokens": 2000}
            if body["stream"]:
                chunks = [
                    {"id": "x", "choices": [{"index": 0, "delta": {"content": "pong"}, "finish_reason": None}]},
                    {"id": "x", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage},
                ]
                text = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
                return self.reply(200, text.encode(), "text/event-stream")
            message = {"role": "assistant", "content": "pong"}
            self.reply(200, {"id": "x", "choices": [{"index": 0, "message": message}], "usage": usage})

    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{http.server_port}/v1"
    monkeypatch.setattr(catalog, "BASE_URL", base)
    monkeypatch.setattr(llm_module, "BASE_URL", base)
    monkeypatch.setattr(catalog, "_cache", {"read_at": 0.0, "models": {}})
    yield state
    http.shutdown()


@pytest.fixture
def model():
    return llm_module.DropRouterLargeLanguageModel([])


def ask(model, name="costly", stream=False, **parameters):
    return list(model.invoke(name, KEY, ASK, parameters, stream=stream, user="end-user-1"))


def test_dify_loads_the_plugin():
    registration = PluginRegistration(DifyPluginEnv())
    provider = next(iter(registration.models_mapping.values()))[0]
    names = {m.model for m in provider.models}
    assert "glm-5.4" in names and len(names) == 7


@pytest.mark.parametrize("stream", [False, True])
def test_answer_cost_and_privacy(server, model, stream):
    chunks = ask(model, stream=stream)
    assert "".join(c.delta.message.content or "" for c in chunks) == "pong"
    assert chunks[-1].delta.usage.total_price == Decimal("0.06")
    assert "user" not in server["calls"][0]
    assert "max_cost_usd" not in server["calls"][0] and "backup_models" not in server["calls"][0]


@pytest.mark.parametrize("stream", [False, True])
def test_backup_answers_when_the_model_is_unavailable(server, model, stream):
    server["status"]["costly"] = 503
    ask(model, stream=stream, backup_models="cheap, costly")
    assert [c["model"] for c in server["calls"]] == ["costly", "cheap"]


@pytest.mark.parametrize("status", [400, 401, 402])
def test_no_backup_for_errors_a_backup_cannot_fix(server, model, status):
    server["status"]["costly"] = status
    with pytest.raises(InvokeError):
        ask(model, backup_models="cheap")
    assert len(server["calls"]) == 1


def test_cap_blocks_before_sending(server, model):
    with pytest.raises(InvokeError, match="over your"):
        ask(model, max_tokens=1000, max_cost_usd=0.01)
    assert server["calls"] == []


def test_cap_moves_to_a_backup_that_fits(server, model):
    ask(model, max_tokens=1000, max_cost_usd=0.01, backup_models="cheap")
    assert [c["model"] for c in server["calls"]] == ["cheap"]


def test_cap_uses_the_higher_listed_price(server, model):
    with pytest.raises(InvokeError, match="over your"):
        ask(model, "backup-price", max_tokens=1000, max_cost_usd=0.01)


def test_credentials(server, model):
    model.validate_credentials("cheap", KEY)
    for name, key in [("cheap", "bad"), ("cheap", ""), ("a-picture", "good")]:
        with pytest.raises(CredentialsValidateFailedError):
            model.validate_credentials(name, {"api_key": key})
    assert server["calls"] == []


def test_any_chat_model_gets_the_same_settings(server, model):
    schema = model.get_customizable_model_schema("cheap", KEY)
    rules = {r.name: r for r in schema.parameter_rules}
    assert schema.model_properties[ModelPropertyKey.CONTEXT_SIZE] == 128000
    assert rules["max_tokens"].max == 64000 and rules["max_tokens"].default == 4096
    assert {"max_cost_usd", "backup_models"} <= rules.keys()
