from aiohttp.test_utils import TestClient, TestServer
from tandemd import config, server


async def test_settings_page_and_config_round_trip_keeps_unknown_keys(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    c = TestClient(TestServer(server.app()))
    await c.start_server()
    page = await c.get("/settings")
    assert page.status == 200 and "Tandem" in await page.text()
    cfg = await (await c.get("/config")).json()
    cfg["other_agent_key"] = {"x": 1}
    cfg["tap_ms"] = 250
    await c.post("/config", json=cfg)
    back = await (await c.get("/config")).json()
    assert back["other_agent_key"] == {"x": 1} and back["tap_ms"] == 250
    await c.close()
