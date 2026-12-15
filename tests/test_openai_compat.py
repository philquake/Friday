from unittest.mock import MagicMock

import pytest

from providers.openai_compat import OpenAICompatibleProvider


@pytest.mark.parametrize(("model", "sends"), [("claude-sonnet-5-5", False), ("gpt-4o", True)])
def test_temperature_is_only_sent_to_non_claude_models(model, sends):
    provider = OpenAICompatibleProvider({"model": model, "temperature": 0.7})
    provider._client = MagicMock()
    provider._client.chat.completions.create.return_value = []

    list(provider.chat([{"role": "user", "content": "hi"}]))

    assert ("temperature" in provider._client.chat.completions.create.call_args.kwargs) is sends
