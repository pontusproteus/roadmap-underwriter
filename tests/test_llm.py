from types import SimpleNamespace

import pytest

from roadmap_underwriter.llm import AnthropicLLM, strict_schema
from roadmap_underwriter.underwriter import SCHEMA


class FakeMessages:
    def __init__(self, text, stop_reason="end_turn"):
        self.text, self.stop_reason, self.kwargs = text, stop_reason, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=self.text)])


def client(text, stop_reason="end_turn"):
    return SimpleNamespace(messages=FakeMessages(text, stop_reason))


def test_uses_structured_outputs_not_forced_tools():
    c = client('{"bets": []}')
    assert AnthropicLLM(client=c, model="m").complete_json("sys", "prompt", SCHEMA) == {"bets": []}
    sent = c.messages.kwargs
    assert "tools" not in sent and "tool_choice" not in sent
    fmt = sent["extra_body"]["output_config"]["format"]
    assert fmt["type"] == "json_schema" and fmt["schema"]["additionalProperties"] is False


def test_strict_schema_closes_objects_and_drops_bounds():
    s = strict_schema(SCHEMA)
    assumption = s["properties"]["bets"]["items"]["properties"]["assumptions"]["items"]
    assert assumption["additionalProperties"] is False
    assert "minimum" not in assumption["properties"]["confidence"]
    assert "minimum" in SCHEMA["properties"]["bets"]["items"]["properties"]["assumptions"]["items"]["properties"]["confidence"]


@pytest.mark.parametrize("text, stop, message", [
    ("{", "max_tokens", "cut off"),
    ("", "refusal", "declined"),
    ("not json", "end_turn", "valid JSON"),
])
def test_unusable_answers_are_explained(text, stop, message):
    with pytest.raises(RuntimeError, match=message):
        AnthropicLLM(client=client(text, stop), model="m").complete_json("s", "p", SCHEMA)


def test_long_answers_are_streamed():
    class Stream:
        def __init__(self, kwargs):
            self.kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get_final_message(self):
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text='{"ok": true}')])

    calls = []

    def stream(**kwargs):
        calls.append(kwargs)
        return Stream(kwargs)

    llm = AnthropicLLM(model="m", client=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    assert llm.complete_json("s", "p", {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}) == {"ok": True}
    assert calls[0]["max_tokens"] == 32000 and "output_config" in calls[0]["extra_body"]
