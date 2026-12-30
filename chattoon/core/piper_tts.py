"""Speech through Piper, for systems without TTS BigLinux (Windows first).

Same contract as :class:`chattoon.core.tts.BigLinuxTTS` — voices(), find(),
suggest(), prewarm(), synthesize() to a WAV with a mouth envelope, cancel(),
cleanup(), shutdown() — so the engine and the interface do not care which one
is speaking. On Linux TTS BigLinux stays the provider whenever it is installed;
Piper only takes over where TTS BigLinux does not exist.

Voices are ONNX models (``<language>-<name>-<quality>.onnx`` plus its ``.json``),
searched in, in order:

* ``$CHATTOON_PIPER_MODEL`` — one explicit model file (development, tests);
* ``$CHATTOON_PIPER_VOICES`` — a folder of models;
* ``voices/piper`` inside the frozen app (``sys._MEIPASS``, the Windows .exe
  ships the Brazilian Portuguese voice "faber" there) or next to the executable;
* ``<data_dir>/voices/piper`` — models the person added by hand.

The Piper engine is GPL-3.0 like ChatToon; the voices are MIT.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

from .config import data_dir
from .tts import TTSCancelled, TTSError, Utterance, Voice, _volume_gain, analyse_wav, to_pcm16

log = logging.getLogger(__name__)

# Voice ids are stable across computers ("piper:pt_BR-faber-medium"), never paths,
# so a settings file can travel between Linux and Windows.
PREFIX = "piper:"
_STEM = re.compile(r"^(?P<lang>[a-z]{2,3})_(?P<region>[A-Za-z]{2,})-(?P<name>.+?)-(?P<quality>low|medium|high)$")


def voice_dirs() -> list[Path]:
    dirs: list[Path] = []
    env = os.environ.get("CHATTOON_PIPER_VOICES")
    if env:
        dirs.append(Path(env))
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        dirs.append(Path(meipass) / "voices" / "piper")
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "voices" / "piper")
    dirs.append(data_dir() / "voices" / "piper")
    seen: list[Path] = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def parse_stem(stem: str) -> Voice | None:
    m = _STEM.match(stem)
    if not m:
        return None
    name = m.group("name").replace("_", " ").strip()
    return Voice(id=PREFIX + stem, name=name[:1].upper() + name[1:],
                 language=f"{m.group('lang')}-{m.group('region').upper()}",
                 backend="piper", quality=m.group("quality"))


def discover_models(dirs: list[Path] | None = None) -> dict[str, Path]:
    """Voice id -> model path. The first folder that has a voice wins."""
    found: dict[str, Path] = {}
    explicit = os.environ.get("CHATTOON_PIPER_MODEL")
    candidates: list[Path] = [Path(explicit)] if explicit else []
    for folder in dirs if dirs is not None else voice_dirs():
        try:
            candidates += sorted(folder.glob("*.onnx"))
        except OSError:
            continue
    for model in candidates:
        voice = parse_stem(model.stem)
        if voice and model.is_file() and voice.id not in found:
            found[voice.id] = model
    return found


def prepare_text(text: str) -> str:
    """Light cleanup for Piper: no emoji, no Markdown, no URLs read aloud."""
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", " ", text)
    text = re.sub(r"[*_`#>|~]", " ", text)
    return " ".join(text.split())


def length_scale(rate: int) -> float:
    """ChatToon rate (-100..100) to Piper length_scale (smaller = faster)."""
    return max(0.6, min(1.6, 1.0 - max(-100, min(100, rate)) / 400.0))


def noise_scale(pitch: int) -> float:
    """The pitch slider becomes expressiveness, like Piper under TTS BigLinux."""
    return max(0.3, min(1.0, 0.667 + max(-100, min(100, pitch)) / 500.0))


def _load_engine():
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        from piper import PiperVoice, SynthesisConfig  # piper-tts < 2.0 name
    return PiperVoice, SynthesisConfig


class PiperTTS:
    """Adapter around the piper-tts Python package (offline, CPU only)."""

    provider = "piper"

    def __init__(self, workdir: Path | None = None, dirs: list[Path] | None = None, engine=None):
        self.workdir = Path(workdir or tempfile.mkdtemp(prefix="chattoon-tts-"))
        self.workdir.mkdir(parents=True, exist_ok=True)
        self._dirs = dirs
        self._engine = engine  # (PiperVoice, SynthesisConfig) — injectable for tests
        self._lock = threading.Lock()  # one synthesis at a time, like the native engine
        self._loaded: dict[str, object] = {}
        self._epoch = 0
        self._job_epoch = 0
        self.error = ""

    # -- catalogue ----------------------------------------------------------

    @property
    def available(self) -> bool:
        try:
            self._piper()
        except TTSError:
            return False
        return bool(discover_models(self._dirs))

    def _piper(self):
        if self._engine is None:
            try:
                self._engine = _load_engine()
            except ImportError as e:
                self.error = "Piper is not installed (package piper-tts)."
                raise TTSError(self.error, "tts-missing") from e
        return self._engine

    def voices(self, refresh: bool = False) -> list[Voice]:
        self._piper()
        models = discover_models(self._dirs)
        if not models:
            self.error = "No Piper voice found. Put a voice model (.onnx) in the voices folder."
            raise TTSError(self.error, "voice-missing")
        voices = [v for stem in (mid.removeprefix(PREFIX) for mid in models)
                  if (v := parse_stem(stem)) is not None]
        return sorted(voices, key=lambda v: (v.language, v.name))

    def find(self, voice_id: str) -> Voice | None:
        try:
            return next((v for v in self.voices() if v.id == voice_id), None)
        except TTSError:
            return None

    def user_default(self) -> Voice | None:
        return None  # no external app owns a default voice here

    def suggest(self, hints: tuple[str, ...], language: str = "pt-BR") -> Voice | None:
        voices = self.voices()
        lang = language.lower()
        same_lang = [v for v in voices if v.language.lower() == lang] or \
                    [v for v in voices if v.language.lower().split("-")[0] == lang.split("-")[0]]
        for hint in hints:
            for v in same_lang:
                if hint.casefold() in (v.id + " " + v.name).casefold():
                    return v
        return same_lang[0] if same_lang else (voices[0] if voices else None)

    def states(self, language: str = "pt-BR") -> dict:
        """Engine-card state, same shape tts_manager.states() returns on Linux."""
        try:
            voices = self.voices()
        except TTSError:
            voices = []
        lang = (language or "pt").lower().split("-")[0]
        in_lang = [v for v in voices if v.language.lower().split("-")[0] == lang]
        state = "ready" if in_lang else "needs_voice" if voices else "not_installed"
        return {"piper": {"state": state, "voices": len(voices), "inLanguage": len(in_lang),
                          "label": "Piper", "voicePackage": "", "downloadable": False}}

    # -- synthesis ----------------------------------------------------------

    def _voice_model(self, voice: Voice):
        models = discover_models(self._dirs)
        model = models.get(voice.id)
        if model is None:
            raise TTSError("The selected Piper voice is not installed", "voice-missing", voice.name)
        if voice.id not in self._loaded:
            piper_voice, _ = self._piper()
            try:
                self._loaded[voice.id] = piper_voice.load(str(model))
            except Exception as e:  # noqa: BLE001 - a broken model must not crash the app
                raise TTSError(f"Could not load the Piper voice: {e}", "voice-broken", voice.name) from e
        return self._loaded[voice.id]

    def prewarm(self, voice: Voice) -> None:
        with self._lock:
            self._voice_model(voice)

    def cancel(self) -> None:
        """Drop the synthesis in progress. Piper runs in-process, so the current
        render finishes in the background and its result is thrown away."""
        self._epoch += 1

    def _is_cancelled(self) -> bool:
        return self._job_epoch != self._epoch

    def synthesize(self, text: str, voice: Voice, rate: int = 0, pitch: int = 0, volume: int = 85,
                   utterance_id: str = "") -> Utterance:
        spoken = prepare_text(text)
        if not spoken:
            raise TTSError("Nothing to say after text cleanup", "no-text")
        if volume <= 0:
            raise TTSError("The voice volume is zero", "no-audio")
        uid = utterance_id or f"u{int(time.time() * 1000)}"
        path = self.workdir / f"{uid}.wav"
        started = time.monotonic()
        epoch = self._epoch
        with self._lock:
            self._job_epoch = epoch
            try:
                if self._is_cancelled():
                    raise TTSCancelled()
                model = self._voice_model(voice)
                _, synthesis_config = self._piper()
                config = synthesis_config(length_scale=length_scale(rate),
                                          noise_scale=noise_scale(pitch), noise_w_scale=0.8)
                with wave.open(str(path), "wb") as wav:
                    model.synthesize_wav(spoken, wav, syn_config=config)
                if self._is_cancelled():
                    raise TTSCancelled()
                if not path.exists() or path.stat().st_size < 100:
                    raise TTSError("The voice engine produced no audio", "no-audio")
                to_pcm16(path, gain=_volume_gain(volume))
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        duration, envelope = analyse_wav(path)
        if duration <= 0.05:
            path.unlink(missing_ok=True)
            raise TTSError("The voice engine produced no audio", "no-audio")
        return Utterance(uid, text, path, duration, envelope, time.monotonic() - started)

    def cleanup(self, keep: int = 20) -> None:
        files = []
        for f in self.workdir.glob("*.wav"):
            try:
                files.append((f.stat().st_mtime, f))
            except OSError:
                pass
        for _, old in sorted(files, reverse=True)[keep:]:
            old.unlink(missing_ok=True)

    def shutdown(self) -> None:
        self.cancel()
        self._loaded.clear()
        shutil.rmtree(self.workdir, ignore_errors=True)


def make_tts():
    """The voice provider for this computer: TTS BigLinux where it exists
    (Linux), Piper everywhere else (Windows, or Linux without TTS BigLinux)."""
    from .tts import BigLinuxTTS

    if sys.platform != "win32":
        biglinux = BigLinuxTTS()
        if biglinux.available:
            return biglinux
        piper = PiperTTS()
        if piper.available:
            return piper
        return biglinux  # keeps the familiar "install TTS BigLinux" guidance
    return PiperTTS()
