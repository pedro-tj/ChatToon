"""Windows preparation: Piper voice backend, platform folders, Ollama installer.

No real 63 MB model and no network: the Piper engine and the HTTP session are fakes.
"""

import asyncio
import struct
import sys
import wave
from pathlib import Path

import pytest

from chattoon.core import config, ollama_service
from chattoon.core.piper_tts import (PiperTTS, discover_models, length_scale, noise_scale,
                                     parse_stem, prepare_text)
from chattoon.core.tts import TTSCancelled, TTSError, Voice


# -- voice catalogue -------------------------------------------------------------

def _model(folder: Path, stem: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}.onnx"
    path.write_bytes(b"fake")
    (folder / f"{stem}.onnx.json").write_text("{}")
    return path


def test_parse_stem():
    v = parse_stem("pt_BR-faber-medium")
    assert (v.id, v.name, v.language, v.backend, v.quality) == \
        ("piper:pt_BR-faber-medium", "Faber", "pt-BR", "piper", "medium")
    assert parse_stem("en_US-lessac-high").language == "en-US"
    assert parse_stem("random-file") is None


def test_discover_models_first_folder_wins(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _model(a, "pt_BR-faber-medium")
    _model(b, "pt_BR-faber-medium")
    _model(b, "en_US-lessac-medium")
    (b / "notes.txt").write_text("x")
    found = discover_models([a, b])
    assert found["piper:pt_BR-faber-medium"].parent == a
    assert set(found) == {"piper:pt_BR-faber-medium", "piper:en_US-lessac-medium"}


def test_prepare_text_and_scales():
    assert prepare_text("Olha **isso** 😀 https://exemplo.com/x agora!") == "Olha isso agora!"
    assert length_scale(0) == 1.0 and length_scale(100) < 1.0 < length_scale(-100)
    assert 0.3 <= noise_scale(-100) < noise_scale(0) < noise_scale(100) <= 1.0


# -- synthesis with a fake engine -------------------------------------------------

class _FakeConfig:
    def __init__(self, **kw):
        self.kw = kw


class _FakeVoice:
    loaded = []

    @classmethod
    def load(cls, path):
        cls.loaded.append(path)
        return cls()

    def synthesize_wav(self, text, wav_file, syn_config=None):
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(22050)
        frames = b"".join(struct.pack("<h", 10000 if (i // 20) % 2 else -10000)
                           for i in range(22050))
        wav_file.writeframes(frames)


def _tts(tmp_path):
    folder = tmp_path / "voices"
    _model(folder, "pt_BR-faber-medium")
    return PiperTTS(workdir=tmp_path / "work", dirs=[folder], engine=(_FakeVoice, _FakeConfig))


def test_piper_voices_suggest_and_states(tmp_path):
    tts = _tts(tmp_path)
    assert tts.available
    voice = tts.suggest(("faber",), "pt-BR")
    assert voice.id == "piper:pt_BR-faber-medium"
    assert tts.find(voice.id) == voice
    assert tts.states("pt-BR")["piper"]["state"] == "ready"
    assert tts.states("en")["piper"]["state"] == "needs_voice"


def test_piper_synthesize_wav_and_envelope(tmp_path):
    tts = _tts(tmp_path)
    voice = tts.voices()[0]
    utt = tts.synthesize("Olá, pessoal!", voice, utterance_id="t1")
    assert utt.path.exists() and utt.duration == pytest.approx(1.0, abs=0.05)
    assert len(utt.envelope) >= 45 and max(utt.envelope) > 0.5
    with wave.open(str(utt.path)) as w:
        assert (w.getnchannels(), w.getsampwidth()) == (1, 2)


def test_piper_missing_voice_and_empty_text(tmp_path):
    tts = _tts(tmp_path)
    ghost = Voice("piper:pt_BR-ninguem-medium", "Ninguém", "pt-BR", "piper")
    with pytest.raises(TTSError):
        tts.synthesize("oi", ghost)
    with pytest.raises(TTSError):
        tts.synthesize("😀😀", tts.voices()[0])


def test_piper_cancel_drops_result(tmp_path):
    tts = _tts(tmp_path)
    voice = tts.voices()[0]
    tts.cancel()  # epoch moves before the job starts
    # simulate a cancel landing during synthesis
    original = _FakeVoice.synthesize_wav

    def cancelling(self, text, wav_file, syn_config=None):
        tts.cancel()
        return original(self, text, wav_file, syn_config)

    _FakeVoice.synthesize_wav = cancelling
    try:
        with pytest.raises(TTSCancelled):
            tts.synthesize("Olá!", voice, utterance_id="t2")
    finally:
        _FakeVoice.synthesize_wav = original
    assert not (tmp_path / "work" / "t2.wav").exists()


def test_piper_no_voices_is_a_clear_error(tmp_path):
    tts = PiperTTS(workdir=tmp_path / "w", dirs=[tmp_path / "empty"], engine=(_FakeVoice, _FakeConfig))
    assert not tts.available
    with pytest.raises(TTSError):
        tts.voices()


# -- platform folders ---------------------------------------------------------------

def test_windows_folders(monkeypatch):
    monkeypatch.setattr(config, "WINDOWS", True)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("APPDATA", r"C:\Users\pedro\AppData\Roaming")
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\pedro\AppData\Local")
    # Path() on POSIX keeps the backslashes; only the shape matters here
    assert config.config_dir().name == "ChatToon"
    assert "Roaming" in str(config.config_dir())
    assert "Local" in str(config.data_dir())
    assert config.cache_dir().name == "Cache"


def test_xdg_still_wins_for_tests(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "WINDOWS", True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.config_dir() == tmp_path / "chattoon"


# -- Ollama installer download --------------------------------------------------------

class _FakeContent:
    def __init__(self, chunks):
        self._chunks = chunks

    async def iter_chunked(self, _size):
        for chunk in self._chunks:
            yield chunk


class _FakeResponse:
    def __init__(self, url, body, status=200):
        self.url = url
        self.status = status
        self.headers = {"Content-Length": str(len(body))}
        self.content = _FakeContent([body])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeSession:
    def __init__(self, response):
        self._response = response

    def get(self, _url):
        return self._response

    async def close(self):
        pass


def _run(coro):
    return asyncio.run(coro)


def test_official_installer_url():
    assert ollama_service.official_installer_url(ollama_service.INSTALLER_URL)
    assert ollama_service.official_installer_url(
        "https://github.com/ollama/ollama/releases/latest/download/OllamaSetup.exe")
    assert not ollama_service.official_installer_url("https://ollama.example.com/OllamaSetup.exe")
    assert not ollama_service.official_installer_url("http://ollama.com/download/OllamaSetup.exe")


def test_download_installer_happy_path(tmp_path):
    body = b"MZ" + b"\0" * 1_100_000
    session = _FakeSession(_FakeResponse(ollama_service.INSTALLER_URL, body))
    seen = []
    result = _run(ollama_service.download_file(
        ollama_service.INSTALLER_URL, tmp_path / "OllamaSetup.exe",
        on_progress=lambda d, t: seen.append((d, t)), session=session))
    assert result["ok"] and result["bytes"] == len(body)
    assert (tmp_path / "OllamaSetup.exe").read_bytes()[:2] == b"MZ"
    assert seen and seen[-1] == (len(body), len(body))


def test_download_installer_refuses_unofficial_redirect(tmp_path):
    session = _FakeSession(_FakeResponse("https://evil.example.com/OllamaSetup.exe", b"MZ" + b"\0" * 10))
    result = _run(ollama_service.download_file(
        ollama_service.INSTALLER_URL, tmp_path / "OllamaSetup.exe", session=session))
    assert result == {"ok": False, "code": "unofficial", "bytes": 0}
    assert not (tmp_path / "OllamaSetup.exe").exists()


def test_download_installer_refuses_error_page(tmp_path):
    session = _FakeSession(_FakeResponse(ollama_service.INSTALLER_URL, b"<html>not found</html>"))
    result = _run(ollama_service.download_file(
        ollama_service.INSTALLER_URL, tmp_path / "OllamaSetup.exe", session=session))
    assert not result["ok"] and result["code"] == "invalid"
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(sys.platform == "win32", reason="Linux guard")
def test_download_installer_not_on_linux():
    service = ollama_service.OllamaService()
    assert _run(service.download_installer()) == {"ok": False, "code": "not-windows"}
