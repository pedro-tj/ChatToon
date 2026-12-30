# ChatToon on Windows

ChatToon also runs on Windows as a ready-made program: unzip, open
`ChatToon.exe`, done. The voice is **Piper** (offline, included in the
download, Brazilian Portuguese voice "Faber" to start) instead of TTS
BigLinux, which only exists on Linux. Everything else — characters, chats,
OBS overlay, balloon/subtitle — is the same program.

## For the streamer

1. Unzip `ChatToon-windows.zip` somewhere you can write (Desktop, Documents…).
   Keep the whole folder together; `ChatToon.exe` needs its neighbours.
2. Open `ChatToon.exe`. Windows may show a blue SmartScreen warning
   ("Windows protected your PC") because the program is not code-signed yet:
   **More info → Run anyway**.
3. The first-run wizard checks the brain and the voice:
   - **Ollama missing?** Press **Install Ollama**. ChatToon downloads the
     official installer from ollama.com and opens it; finish the installer
     (no administrator password needed) and ChatToon notices when Ollama is
     running. Then download a model in the AI page, as on Linux.
   - **Voice** should already say "Ready" (Piper, included).
4. Add the overlay to OBS exactly as on Linux (browser source with the
   address ChatToon shows).

Settings, memory and logins live in `%APPDATA%\ChatToon` and
`%LOCALAPPDATA%\ChatToon`. Extra Piper voices: put the `.onnx` + `.onnx.json`
files in `%LOCALAPPDATA%\ChatToon\voices\piper` and press "Check again" on
the Voice page. Logins are kept in a private file (there is no Secret
Service keyring on Windows).

Known limits of this first Windows version:

- One bundled voice (Faber, pt-BR). More voices can be added by hand as
  above; a download button inside the app is future work.
- The TikTok extra (`chattoon extras install tiktok`) needs Python on the
  computer; the other platforms work without it.
- Dictation (faster-whisper) is not bundled.
- The .exe is not code-signed, hence the SmartScreen warning.

## Test checklist (fresh Windows PC)

- [ ] Unzip and open `ChatToon.exe` (SmartScreen: More info → Run anyway).
- [ ] Wizard opens; voice step says Piper is ready; "Hear it" speaks.
- [ ] Without Ollama installed: **Install Ollama** downloads from ollama.com,
      the installer opens, and after finishing ChatToon shows Ollama running.
- [ ] Download a model in the AI page and select it.
- [ ] Spectator test message: the character answers and speaks; balloon and
      subtitle modes both show.
- [ ] OBS browser source with the overlay address shows the character and
      plays the voice.
- [ ] Connect one chat (e.g. YouTube) and send a real message.
- [ ] Close and reopen: settings and the chosen voice/model are remembered.
- [ ] `ChatToon.exe doctor` in a terminal reports Ollama and Piper.

## Building it

The build runs on GitHub Actions (`.github/workflows/windows-build.yml`):
**Actions → Windows build → Run workflow**, then download the
`ChatToon-windows` artifact. A `v*` tag builds it too. Nothing is published
automatically.

Locally, on Windows with Python 3.12:

```powershell
python -m pip install ".[windows]" pyinstaller
python packaging/windows/fetch_voice.py   # bundled voice, checksum pinned
python packaging/windows/make_icon.py
pyinstaller packaging/windows/chattoon.spec --noconfirm
# result: dist\ChatToon\ChatToon.exe (folder build; zip the whole folder)
```

Folder ("onedir") instead of a single file: Qt/QML, QtWebEngine and the
63 MB voice model start faster and more reliably from a folder, and the
voice files stay visible and replaceable. Expect a few hundred MB unzipped
(Qt + WebEngine + onnxruntime + voice); the zip is considerably smaller.

The voice model is not in git. `fetch_voice.py` downloads
`pt_BR-faber-medium` from the official piper-voices repository on Hugging
Face and verifies its SHA-256 before the build uses it. Piper is GPL-3.0
like ChatToon; the voices are MIT.
