import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.asyncio

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr("core.registry.discover_plugins", lambda: None)
    monkeypatch.setattr("desktop.api_server._proactive", None)
    import tempfile

    from core.automations import AutomationEngine

    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    tmp.close()
    fresh_engine = AutomationEngine(file_path=tmp.name)
    monkeypatch.setattr("core.automations.get_automation_engine", lambda: fresh_engine)
    sys.modules.pop("desktop.api_server", None)
    import importlib

    import desktop.api_server as api

    importlib.reload(api)
    api._API_SECRET = "test-secret"
    api._FRONTEND_ORIGIN = "http://localhost:5173"
    return api.app


@pytest.fixture
def headers():
    return {"X-API-Key": "test-secret"}


class TestProviderSwitch:
    @pytest.fixture(autouse=True)
    def isolated_config(self, tmp_path, monkeypatch):
        from config import providers as cfg_mod

        monkeypatch.setattr(cfg_mod, "_OVERRIDE_PATH", str(tmp_path / "active_provider.json"))
        monkeypatch.setattr(cfg_mod, "CONFIG_PATH", str(tmp_path / "missing.toml"))
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        monkeypatch.setattr("core.blackout.is_blackout", lambda: False)

    async def test_get_lists_three_providers(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/provider", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["active"] == "ollama"
        assert [p["name"] for p in data["providers"]] == ["claude", "ollama", "openrouter"]

    async def test_switch_requires_auth(self, app):
        async with app.test_client() as client:
            resp = await client.put("/api/v1/provider", json={"provider": "ollama"})
        assert resp.status_code == 401

    async def test_unknown_provider_rejected(self, app, headers):
        async with app.test_client() as client:
            resp = await client.put("/api/v1/provider", json={"provider": "skynet"}, headers=headers)
        assert resp.status_code == 422

    async def test_unconfigured_claude_gives_helpful_409(self, app, headers):
        async with app.test_client() as client:
            resp = await client.put("/api/v1/provider", json={"provider": "claude"}, headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 409
        assert "ANTHROPIC_API_KEY" in data["error"]
        assert data["active"] == "ollama"

    async def test_switch_to_configured_claude_persists_and_resets(self, app, headers, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        resets = []
        monkeypatch.setattr("agent.llm.reset_provider", lambda: resets.append(1))
        async with app.test_client() as client:
            resp = await client.put("/api/v1/provider", json={"provider": "claude"}, headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["active"] == "claude"
        assert resets == [1]

    async def test_blackout_blocks_cloud_providers(self, app, headers, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setattr("core.blackout.is_blackout", lambda: True)
        async with app.test_client() as client:
            resp = await client.put("/api/v1/provider", json={"provider": "claude"}, headers=headers)
        assert resp.status_code == 409


class TestHealth:
    async def test_health_ok(self, app):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/health")
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["status"] == "ok"

    async def test_health_returns_sessions(self, app):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/health")
            data = await resp.get_json()
        assert "sessions" in data


class TestTts:
    async def test_tts_requires_auth(self, app):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/tts", json={"text": "hi"})
        assert resp.status_code == 401

    async def test_tts_empty_text_rejected(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/tts", json={"text": "  "}, headers=headers)
        assert resp.status_code == 422

    async def test_tts_long_text_rejected(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/tts", json={"text": "x" * 2001}, headers=headers)
        assert resp.status_code == 422

    async def test_tts_unavailable_returns_503(self, app, headers, monkeypatch):
        monkeypatch.setattr("voice.kokoro_tts.is_available", lambda: False)
        async with app.test_client() as client:
            resp = await client.post("/api/v1/tts", json={"text": "hello"}, headers=headers)
            status = await client.get("/api/v1/tts/status", headers=headers)
            data = await status.get_json()
        assert resp.status_code == 503
        assert data["available"] is False

    async def test_tts_returns_wav_with_persona_voice(self, app, headers, monkeypatch):
        calls = []

        def fake_synth(text, voice, speed):
            calls.append((voice, speed))
            return b"RIFFfake"

        monkeypatch.setattr("voice.kokoro_tts.is_available", lambda: True)
        monkeypatch.setattr("voice.kokoro_tts.synthesize", fake_synth)
        async with app.test_client() as client:
            resp = await client.post("/api/v1/tts", json={"text": "hello", "persona": "jarvis"}, headers=headers)
            body = await resp.get_data()
        assert resp.status_code == 200
        assert resp.mimetype == "audio/wav"
        assert body == b"RIFFfake"
        assert calls == [("bf_emma", 0.9)]


class TestChat:
    async def test_chat_requires_message(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/chat", json={}, headers=headers)
        assert resp.status_code == 422

    async def test_chat_empty_message_rejected(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/chat", json={"message": ""}, headers=headers)
        assert resp.status_code == 422

    async def test_chat_long_message_rejected(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/chat", json={"message": "x" * 10001}, headers=headers)
        assert resp.status_code == 422

    async def test_chat_returns_event_stream(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/chat", json={"message": "hello"}, headers=headers)
        assert resp.status_code == 200
        assert resp.mimetype == "text/event-stream"


class TestSessions:
    async def test_list_sessions_empty(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/sessions", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["sessions"] == []

    async def test_create_session(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/sessions", json={"language": "english"}, headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 201
        assert "session_id" in data
        assert data["language"] == "english"

    async def test_create_session_invalid_language(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/sessions", json={"language": "french"}, headers=headers)
        assert resp.status_code == 422

    async def test_delete_session(self, app, headers):
        async with app.test_client() as client:
            create = await client.post("/api/v1/sessions", json={"language": "english"}, headers=headers)
            sid = (await create.get_json())["session_id"]
            resp = await client.delete(f"/api/v1/sessions/{sid}", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["status"] == "deleted"

    async def test_delete_nonexistent_session(self, app, headers):
        async with app.test_client() as client:
            resp = await client.delete("/api/v1/sessions/nonexistent", headers=headers)
        assert resp.status_code == 404


class TestMetrics:
    async def test_metrics_endpoint(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/metrics", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "llm_calls" in data


class TestSystemInfo:
    async def test_system_info(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/system-info", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "hostname" in data
        assert "os" in data


class TestOutputDir:
    async def test_get_default_output_dir(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/output-dir?session_id=default", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "output_dir" in data

    async def test_set_output_dir(self, app, headers):
        async with app.test_client() as client:
            resp = await client.put(
                "/api/v1/output-dir", json={"session_id": "default", "path": "/tmp/friday_output"}, headers=headers
            )
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["status"] == "ok"

    async def test_set_output_dir_traversal_rejected(self, app, headers):
        async with app.test_client() as client:
            resp = await client.put(
                "/api/v1/output-dir", json={"session_id": "default", "path": "../etc/passwd"}, headers=headers
            )
        assert resp.status_code == 422


class TestMemory:
    async def test_memory_list(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/memory", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "vector_memories" in data

    async def test_memory_search_empty(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/memory/search", json={"query": ""}, headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["count"] == 0

    async def test_memory_search(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/memory/search", json={"query": "test"}, headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "results" in data

    async def test_memory_clear(self, app, headers):
        async with app.test_client() as client:
            resp = await client.delete("/api/v1/memory", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["success"] is True


class TestKnowledgeGraph:
    async def test_knowledge_list(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/knowledge", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "entities" in data

    async def test_knowledge_store_requires_text(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/knowledge", json={}, headers=headers)
        assert resp.status_code == 422

    async def test_knowledge_store_and_query(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/knowledge", json={"text": "the beta orb and Sarah"}, headers=headers)
            data = await resp.get_json()
            assert resp.status_code == 200
            assert data["count"] >= 0

            resp2 = await client.post("/api/v1/knowledge/query", json={"term": "sarah"}, headers=headers)
            data2 = await resp2.get_json()
        assert resp2.status_code == 200
        assert any(r["name"].lower() == "sarah" for r in data2["results"])

    async def test_knowledge_continuity(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/knowledge/continuity", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "continuity" in data


class TestComputerControl:
    async def test_computer_status(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/computer/status", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "platform" in data
        assert "mouse_keyboard" in data

    async def test_computer_windows(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/computer/windows", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "windows" in data

    async def test_computer_summary(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/computer/summary", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "available" in data
        assert "windows" in data


class TestPluginMarketplace:
    async def test_list_plugins(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/plugins", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "plugins" in data
        assert len(data["plugins"]) > 0

    async def test_install_missing_plugin(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/plugins/install", headers=headers, json={"name": "__nope__"})
        assert resp.status_code == 404

    async def test_install_requires_name(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/plugins/install", headers=headers, json={})
        assert resp.status_code == 422


class TestCustomTools:
    async def test_list_custom_tools(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/tools/custom", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "tools" in data

    async def test_create_requires_description(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/tools/custom", headers=headers, json={})
        assert resp.status_code == 422


class TestRag:
    async def test_search_requires_query(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/rag/search", headers=headers, json={})
        assert resp.status_code == 422

    async def test_ingest_requires_text(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/rag/ingest", headers=headers, json={"title": "x"})
        assert resp.status_code == 422


class TestPrivacy:
    async def test_privacy_status(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/privacy", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "enabled" in data
        assert "local_provider" in data

    async def test_privacy_toggle(self, app, headers, monkeypatch, tmp_path):
        # Keep the toggle out of the real memory_store, or running tests switches blackout on.
        monkeypatch.setattr("core.blackout._STORE_PATH", str(tmp_path / "blackout.json"))
        monkeypatch.setattr("core.blackout._enabled", None)
        async with app.test_client() as client:
            resp = await client.post("/api/v1/privacy", headers=headers, json={"enabled": True})
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["enabled"] is True


class TestAutomations:
    async def test_list_automations_empty(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/automations", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["automations"] == []

    async def test_create_automation(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post(
                "/api/v1/automations",
                json={
                    "name": "Daily Briefing",
                    "trigger_type": "cron",
                    "trigger_config": {"cron": "0 8 * * *"},
                    "action": "briefing",
                },
                headers=headers,
            )
            data = await resp.get_json()
        assert resp.status_code == 201
        assert data["name"] == "Daily Briefing"
        assert data["trigger_type"] == "cron"

    async def test_create_automation_invalid(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post(
                "/api/v1/automations",
                json={
                    "name": "",
                    "trigger_type": "invalid",
                    "action": "",
                },
                headers=headers,
            )
        assert resp.status_code == 422

    async def test_get_automation(self, app, headers):
        async with app.test_client() as client:
            create = await client.post(
                "/api/v1/automations",
                json={
                    "name": "Test",
                    "trigger_type": "event",
                    "trigger_config": {},
                    "action": "notification",
                },
                headers=headers,
            )
            aid = (await create.get_json())["id"]
            resp = await client.get(f"/api/v1/automations/{aid}", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["name"] == "Test"

    async def test_get_automation_not_found(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/automations/nonexistent", headers=headers)
        assert resp.status_code == 404

    async def test_update_automation(self, app, headers):
        async with app.test_client() as client:
            create = await client.post(
                "/api/v1/automations",
                json={
                    "name": "Original",
                    "trigger_type": "cron",
                    "trigger_config": {"cron": "0 9 * * *"},
                    "action": "notification",
                },
                headers=headers,
            )
            aid = (await create.get_json())["id"]
            resp = await client.put(f"/api/v1/automations/{aid}", json={"name": "Updated"}, headers=headers)
            data = await resp.get_json()
        assert data["name"] == "Updated"

    async def test_delete_automation(self, app, headers):
        async with app.test_client() as client:
            create = await client.post(
                "/api/v1/automations",
                json={
                    "name": "ToDelete",
                    "trigger_type": "event",
                    "trigger_config": {},
                    "action": "notification",
                },
                headers=headers,
            )
            aid = (await create.get_json())["id"]
            resp = await client.delete(f"/api/v1/automations/{aid}", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["status"] == "deleted"

    async def test_toggle_automation(self, app, headers):
        async with app.test_client() as client:
            create = await client.post(
                "/api/v1/automations",
                json={
                    "name": "ToggleMe",
                    "trigger_type": "cron",
                    "trigger_config": {"cron": "* * * * *"},
                    "action": "notification",
                },
                headers=headers,
            )
            aid = (await create.get_json())["id"]
            resp = await client.post(f"/api/v1/automations/{aid}/toggle", headers=headers)
            data = await resp.get_json()
        assert data["enabled"] is False

    async def test_trigger_automation(self, app, headers):
        async with app.test_client() as client:
            create = await client.post(
                "/api/v1/automations",
                json={
                    "name": "TriggerMe",
                    "trigger_type": "event",
                    "trigger_config": {},
                    "action": "notification",
                    "action_params": {"message": "hello"},
                },
                headers=headers,
            )
            aid = (await create.get_json())["id"]
            resp = await client.post(f"/api/v1/automations/{aid}/trigger", headers=headers)
            data = await resp.get_json()
        assert data["type"] == "notification"


class TestUnits:
    @pytest.fixture(autouse=True)
    def isolated_units(self, tmp_path, monkeypatch):
        from core import units

        monkeypatch.setattr(units, "_STORE_PATH", str(tmp_path / "units.json"))

    async def test_default_is_celsius(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/units", headers=headers)
            data = await resp.get_json()
        assert data == {"temperature": "c"}

    async def test_put_requires_auth(self, app):
        async with app.test_client() as client:
            resp = await client.put("/api/v1/units", json={"temperature": "f"})
        assert resp.status_code == 401

    async def test_put_rejects_bad_value(self, app, headers):
        async with app.test_client() as client:
            resp = await client.put("/api/v1/units", json={"temperature": "kelvin"}, headers=headers)
        assert resp.status_code == 422

    async def test_weather_uses_saved_unit(self, app, headers, monkeypatch):
        import sys

        class FakeResp:
            def json(self):
                return {"current": {"temperature_2m": 20.0, "apparent_temperature": 0.0, "weather_code": 0}}

        class FakeClient:
            url = ""

            async def get(self, *args, **kwargs):
                self.url = args[0]
                return FakeResp()

        fake_client = FakeClient()
        monkeypatch.setattr(sys.modules["desktop.api_server"], "get_async_client", lambda: fake_client)
        async with app.test_client() as client:
            await client.put("/api/v1/units", json={"temperature": "f"}, headers=headers)
            resp = await client.get("/api/v1/weather?lat=1&lon=2", headers=headers)
            data = await resp.get_json()
        assert data["temperature"] == 68.0
        assert data["feels_like"] == 32.0
        assert data["unit"] == "F"
        assert "temperature_unit=fahrenheit" not in fake_client.url

    async def test_weather_rejects_invalid_coordinates(self, app, headers):
        async with app.test_client() as client:
            invalid = await client.get("/api/v1/weather?lat=abc&lon=2", headers=headers)
            out_of_range = await client.get("/api/v1/weather?lat=91&lon=2", headers=headers)
        assert invalid.status_code == 422
        assert out_of_range.status_code == 422

    async def test_put_persists(self, app, headers):
        async with app.test_client() as client:
            await client.put("/api/v1/units", json={"temperature": "F"}, headers=headers)
            resp = await client.get("/api/v1/units", headers=headers)
            data = await resp.get_json()
        assert data == {"temperature": "f"}


class TestAlerts:
    async def test_alerts_list(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/alerts", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert "alerts" in data

    async def test_alerts_returns_list(self, app, headers, monkeypatch):
        import desktop.api_server as api

        class FakeAlert:
            def to_dict(self):
                return {"id": "1", "message": "Test alert"}

        class FakeProactive:
            async def get_alerts(self):
                return [FakeAlert()]

        monkeypatch.setattr(api, "get_proactive", lambda: FakeProactive())

        async with app.test_client() as client:
            resp = await client.get("/api/v1/alerts", headers=headers)
            data = await resp.get_json()

        assert resp.status_code == 200
        assert isinstance(data["alerts"], list)
        assert len(data["alerts"]) == 1
        assert data["count"] == 1

    async def test_alerts_requires_auth(self, app):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/alerts")

        assert resp.status_code == 401

    async def test_alerts_empty(self, app, headers, monkeypatch):
        import desktop.api_server as api

        class FakeProactive:
            async def get_alerts(self):
                return []

        monkeypatch.setattr(api, "get_proactive", lambda: FakeProactive())

        async with app.test_client() as client:
            resp = await client.get("/api/v1/alerts", headers=headers)
            data = await resp.get_json()

        assert resp.status_code == 200
        assert data["alerts"] == []
        assert data["count"] == 0


class TestVision:
    async def test_vision_analyze_no_image(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/vision/analyze", json={}, headers=headers)
        assert resp.status_code == 422

    async def test_vision_screen(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/vision/screen", headers=headers)
        assert resp.status_code == 200


class TestApprovals:
    async def test_list_approvals_empty(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/approvals", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["approvals"] == []

    async def test_resolve_unknown_approval_404(self, app, headers):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/approvals/nope", json={"allowed": True}, headers=headers)
        assert resp.status_code == 404

    async def test_resolve_approval(self, app, headers):
        from core.security import get_approval_registry

        request_id = get_approval_registry().request("delete_file", {"path": "x"})
        async with app.test_client() as client:
            resp = await client.post(f"/api/v1/approvals/{request_id}", json={"allowed": True}, headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data["allowed"] is True
        assert get_approval_registry().wait(request_id, timeout=0.1) is True


class TestAuth:
    async def test_unauthorized_without_key(self, app):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/metrics")
        assert resp.status_code == 401

    async def test_authorized_with_correct_key(self, app, headers):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/metrics", headers=headers)
        assert resp.status_code == 200

    async def test_health_does_not_require_auth(self, app):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/health")
        assert resp.status_code == 200


class TestStt:
    async def test_stt_requires_auth(self, app):
        async with app.test_client() as client:
            resp = await client.post("/api/v1/stt", data=b"x")
        assert resp.status_code == 401

    async def test_stt_unavailable_returns_503(self, app, headers, monkeypatch):
        monkeypatch.setattr("voice.whisper_stt.is_available", lambda: False)
        async with app.test_client() as client:
            resp = await client.post("/api/v1/stt", data=b"x", headers=headers)
        assert resp.status_code == 503

    async def test_stt_empty_body_rejected(self, app, headers, monkeypatch):
        monkeypatch.setattr("voice.whisper_stt.is_available", lambda: True)
        async with app.test_client() as client:
            resp = await client.post("/api/v1/stt", data=b"", headers=headers)
        assert resp.status_code == 422

    async def test_stt_returns_text(self, app, headers, monkeypatch):
        monkeypatch.setattr("voice.whisper_stt.is_available", lambda: True)
        monkeypatch.setattr("voice.whisper_stt.transcribe", lambda wav: "open the pod bay doors")
        async with app.test_client() as client:
            resp = await client.post("/api/v1/stt", data=b"RIFFfake", headers=headers)
            data = await resp.get_json()
        assert resp.status_code == 200
        assert data == {"text": "open the pod bay doors"}


class TestRequestGuard:
    async def test_other_site_cannot_change_settings(self, app):
        from core import blackout

        blackout.set_blackout(True)
        headers = {"Origin": "https://evil.example", "Content-Type": "text/plain"}
        async with app.test_client() as client:
            resp = await client.post("/api/v1/privacy", headers=headers, data="x")
        assert resp.status_code == 403
        assert blackout.is_blackout()

    async def test_foreign_host_rejected_without_secret(self, app, monkeypatch):
        monkeypatch.setattr("desktop.api_server._API_SECRET", "")
        async with app.test_client() as client:
            resp = await client.get("/api/v1/health", headers={"Host": "evil.example:8080"})
        assert resp.status_code == 403

    async def test_app_origin_allowed(self, app):
        async with app.test_client() as client:
            resp = await client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
        assert resp.status_code == 200

    async def test_own_origin_is_only_trusted_on_a_local_host(self, app, headers):
        rebound = {**headers, "Host": "evil.example:8080", "Origin": "http://evil.example:8080"}
        async with app.test_client() as client:
            resp = await client.get("/api/v1/health", headers=rebound)
        assert resp.status_code == 403

    async def test_built_ui_is_served_and_may_call_the_api(self, app, tmp_path, monkeypatch):
        (tmp_path / "index.html").write_text("<title>Friday</title>", encoding="utf-8")
        monkeypatch.setattr("desktop.api_server._DIST", str(tmp_path))
        async with app.test_client() as client:
            page = await client.get("/")
            health = await client.get(
                "/api/v1/health", headers={"Host": "localhost:8080", "Origin": "http://localhost:8080"}
            )
            missing = await client.get("/api/v1/nope")
            escape = await client.get("/..%2f..%2fREADME.md")
        assert b"Friday" in await page.get_data()
        assert health.status_code == 200 and missing.status_code == 404
        assert b"# " not in await escape.get_data()

    async def test_blackout_drops_cached_provider_and_blocks_feeds(self, app, headers, monkeypatch):
        from agent import llm

        monkeypatch.setattr(llm, "_provider", object())
        async with app.test_client() as client:
            resp = await client.post("/api/v1/privacy", headers=headers, json={"enabled": True})
            news = await client.get("/api/v1/news", headers=headers)
        assert resp.status_code == 200
        assert llm._provider is None
        assert news.status_code == 503
