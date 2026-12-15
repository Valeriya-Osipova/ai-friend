import config
from providers import select_provider


def test_precedence(tmp_path, monkeypatch):
    folder = tmp_path / "backend"
    folder.mkdir()
    monkeypatch.setattr(config, "ROOT", folder)
    for name in ("CHAT_MODE","OPENAI_API_KEY","OPENAI_MODEL","CONTEXT_MAX_CHARS","MEMORY_LIMIT"):
        monkeypatch.delenv(name, raising=False)
    assert select_provider().mode == "demo"
    (folder/".env").write_text("CHAT_MODE=openai\nOPENAI_MODEL=old\nMEMORY_LIMIT=3\n")
    assert select_provider().state == "configuration_error"
    assert config.Settings.read().model == "old"
    (tmp_path/".env").write_text("CHAT_MODE=demo\nMEMORY_LIMIT=4\nCONTEXT_MAX_CHARS=9000\n")
    assert select_provider().mode == "demo"
    assert config.MemorySettings.read().limit == 4
    assert config.context_budget() == 9000
    monkeypatch.setenv("MEMORY_LIMIT","7")
    assert config.MemorySettings.read().limit == 7
