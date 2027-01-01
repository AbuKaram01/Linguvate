# Architecture

Linguvate is a GTK 4 desktop application over a GUI-free core. The core
turns videos and subtitle files into (translated) subtitle files and
translates text; the interface only drives it.

## Layers

```mermaid
flowchart TD
    GUI["gui/ — GTK 4 + libadwaita"] --> SVC["services/ — model downloads"]
    GUI --> CORE["core/ — pipelines, engines, I/O"]
    SVC --> CORE
    CORE --> ENG["faster-whisper · llama-cpp-python · Tesseract"]
```

`core/` imports nothing from `gui/` or `services/`. Progress leaves it
through plain callbacks, so the same code can be driven from a window or
a test.

## Layout

```
src/linguvate/
├── config.py        Persistent settings (AppConfig)
├── winsupport.py    Windows start-up: GTK runtime, bundled DLLs, notifications
├── core/            Pipelines, engines, storage. No GUI code
├── services/        DownloadManager: background model downloads
└── gui/             Application, main window, dialogs
    └── tabs/        Video tab, Text tab
```

| Module (`core/`) | Responsibility |
|------------------|----------------|
| `pipelines.py` | `BatchPipeline`: the two-phase batch job |
| `transcription.py` | Whisper loading, language detection, transcription |
| `translation.py` | Subtitle translation, one line at a time |
| `text_translation.py` | Free-text translation, streamed |
| `llm_safety.py` | Prompt-injection defenses shared by both engines |
| `llm_loader.py`, `llm_settings.py` | GGUF loading, sampling settings |
| `native_backend.py` | Loads llama.cpp's CPU backend that suits the processor (see below) |
| `subtitle_io.py` | Tolerant SRT/VTT reading, atomic SRT writing |
| `checkpoint.py` | Saved progress and resume |
| `ocr.py`, `ocr_options.py` | Tesseract runner and its settings |
| `ascii_paths.py` | Keeps non-ASCII paths away from `tesseract.exe` |
| `tessdata_manager.py` | OCR language-data downloads |
| `catalog.py`, `downloads.py` | Fixed model catalog, resumable downloader |
| `history.py` | SQLite history of translated text |
| `video_history.py` | SQLite history of finished video jobs, a file of its own |
| `sqlite_store.py` | Shared base of both histories: schema versions, damaged-file handling |
| `ui_state.py` | Remembered UI state |
| `languages.py` | The 67 supported languages |
| `paths.py`, `hardware.py`, `cancel.py`, `engines.py` | Locations, device choice, cancellation, optional-library checks |
| `power.py` | Turns the computer off when a job ends |

## Video pipeline

```
inputs (videos, .srt, .vtt)
│
├─ Phase 1  Whisper loaded once
│    subtitle file: read it
│    video: saved transcript? use it : transcribe, then save it
│
└─ Phase 2  Whisper released, LLM loaded once
     per input × target language:
       resume the line journal → translate each line
       → write the output atomically → mark it done
```

In *Transcribe only* mode the job has no target language and phase 2 is
skipped. Saved progress is discarded when the job finishes.

## Design decisions

* **One heavy model at a time.** Whisper and the LLM are each loaded once
  per batch and never together.
* **Cooperative cancellation.** Stop raises `OperationCancelled` at
  checkpoints; nothing is killed, so files and models stay consistent.
* **Resume without trust.** Saved state carries a fingerprint of its
  input, languages and models. A mismatch is discarded. Each translated
  line is journaled and fsynced.
* **Atomic writes.** Temp file, then `os.replace`. A damaged state file is
  moved to `*.broken` instead of blocking start-up.
* **Two translation engines.** Subtitles and free text need different
  prompts and token budgets. Both share `llm_safety`.
* **Fixed catalog.** The application only downloads what `catalog.py`
  lists.
* **Optional engines.** The app starts without faster-whisper or
  llama-cpp-python and reports the gap only when a job needs it.
* **One llama.cpp for every x86-64 processor.** llama.cpp compiles its
  matrix kernels for one set of CPU instructions. A build for AVX-512 stops
  with "illegal instruction" (Windows error `0xC000001D`) on a processor
  without it, such as an Intel Core i7-6820HQ, and the maintainers' prebuilt
  Windows wheel is built for whatever their build machine has: one release
  was AVX2, the next AVX-512. The Windows installer therefore compiles
  llama.cpp as a family of backends (`ggml-cpu-x64.dll`, `-haswell`,
  `-skylakex` ...) and `core/native_backend.py` makes llama.cpp load the
  best one for the processor before the first model is loaded. AVX2 and
  AVX-512 processors keep their fast kernels. `LINGUVATE_CPU_VARIANT=<name>`
  forces one backend. If the library still hits an unsupported instruction,
  the error says so instead of showing a raw Windows code.
* **Threads.** Blocking inference runs on worker threads; results return
  to the GTK main thread through `gui/dispatch.py`.

## Persistence

Locations follow XDG on Linux and `%APPDATA%` / `%LOCALAPPDATA%` on
Windows. `XDG_CONFIG_HOME`, `XDG_DATA_HOME` and `XDG_STATE_HOME` override
both.

| Item | Folder | Content |
|------|--------|---------|
| `config.json` | config | Preferences |
| `state.json` | state | Window and tab state |
| `history.db` | data | Text translation history (SQLite) |
| `video_history.db` | data | Video job history (SQLite) |
| `resume/` | data | Saved job progress |
| `models/` | data, or a folder you choose | Downloaded models |
| `tessdata/<tier>/` | data | OCR language data |

## Packaging

| Target | How |
|--------|-----|
| `.deb`, `.rpm` | `packaging/build.sh`. Ships the sources to `/opt/linguvate`; `setup-venv` creates `/opt/linguvate/venv` and installs the libraries |
| Arch | `packaging/arch/PKGBUILD`. Same setup script; a pacman hook rebuilds the environment after a Python upgrade |
| Windows | `packaging/build-windows.ps1` compiles an Inno Setup installer that bundles GTK 4, Tesseract, the Python installer, a wheelhouse and the VC++ runtime, then runs `scripts/install-windows.ps1` |

The Windows wheelhouse compiles llama.cpp from source (`-DGGML_NATIVE=OFF
-DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON`), which needs the Visual
Studio Build Tools (C++ workload), and `scripts/llama_cpu_check.py` fails the
build when the result needs AVX-512. `build-windows.ps1 -PrebuiltLlama` takes
the maintainers' wheel instead (faster, but it is only checked, and warned
about). `install-windows.ps1` runs the same check on the wheel that ends up
installed. Over an older installation, whose wheel needs AVX-512 and which pip
would keep, it puts the installer's own wheel in place; for a wheel that it
downloads it compiles one for the machine when the processor lacks AVX-512.

Each Linux format has a `linguvate` (CPU) and a `linguvate-cuda` variant; the
variant decides how `llama-cpp-python` is built.

## Testing and CI

The `tests/` suite runs with pytest; GUI tests run under Xvfb on Linux.
Ruff is configured in `pyproject.toml`.

* **Every push and pull request:** `linux`, `windows-core`, `windows-gtk`,
  `installer`, `linux-packages` (installs the packages in a container per
  supported distribution).
* **Manual:** `windows-installer-run`, `windows-full-install`.
