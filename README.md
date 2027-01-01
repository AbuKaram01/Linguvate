# Linguvate

*Every Course. Your Language.*

Linguvate breaks language barriers so that learners can understand and
learn from educational courses and content, whatever the original
language. It is an offline desktop app that turns video into subtitles,
translates them, and translates text, including text read from images.
Speech recognition, translation and OCR all run on your computer.

## Why Linguvate?

* **Fully offline:** No cloud service, account or telemetry. The only
  network use is downloading models.
* **Whole courses at once:** Pick a folder; sub-folders are searched and
  the output can mirror its structure.
* **Resumable:** Progress is saved as a job runs. A stopped or crashed
  batch continues where it left off instead of starting over.
* **Contained translator:** The model only ever translates. The prompt is
  fixed, input is fenced off against prompt injection, and suspicious
  output falls back to the original text.
* **Safe writes:** Subtitle files are saved completely or not at all.

## What it does

**Video tab:** Give it a video or a folder and get a subtitle file
(`.srt`) in the video's own language, or translated into one or several
languages at once. An existing `.srt` / `.vtt` file can be translated too;
the result is always `.srt`.

Subtitle input is cleaned before translation:

* Formatting tags (`<i>`, `<c>`, `<v Anna>`, `{\an8}`) are removed and
  entities such as `&amp;` are decoded.
* A two-line cue stays a two-line cue.
* The repeated lines of YouTube automatic captions (as downloaded by
  `yt-dlp`) are kept once.

**Text tab:** Translate pasted text, or extract it from an image (OCR)
and translate that. Finished translations are kept in a local text history.
Finished video jobs are kept in a separate video history. Both can be
turned off and cleared in *Preferences*.

67 languages are supported for transcription, translation and OCR.

## Models

Downloaded from inside the app on first use, with resume.

| Role | Model | Size |
|------|-------|------|
| Speech | Whisper large-v3-turbo (recommended) | ≈ 1.6 GB |
| Speech | Whisper large-v3 | ≈ 3.1 GB |
| Translation | Gemma 4 E2B, Q4 / Q6 / Q8 | ≈ 3.2 / 4.7 / 5.3 GB |
| Translation | Gemma 4 E4B, Q4 / Q6 / Q8 | ≈ 5.1 / 7.5 / 8.7 GB |

OCR language data is fetched from Tesseract's official repositories at
three quality tiers: `fast`, `standard`, `best`.

## Installation

### Pre-built packages (recommended)

Download the latest release for your system from the
[Releases](https://github.com/AbuKaram01/Linguvate/releases) page.

**Debian / Ubuntu**
```sh
sudo apt install ./linguvate_0.1.0_amd64.deb
```

**Fedora / RHEL**
```sh
sudo dnf install ./linguvate-0.1.0-1.x86_64.rpm
```

**Arch Linux**
```sh
packaging/build-arch.sh && sudo pacman -U packaging/dist/linguvate-0.1.0-1-x86_64.pkg.tar.*
```

**Windows 10 / 11 (64-bit)**

Run `linguvate-0.1.0-windows-setup.exe`. It installs per user, needs no
administrator rights, and carries GTK 4, Tesseract and the Python
libraries.

> **Note:** Linux packages ship no Python libraries. On install, a private
> environment is created in `/opt/linguvate/venv` and the libraries are
> installed from PyPI. This needs internet access and a C++ toolchain
> (`llama-cpp-python` is compiled). If it fails, fix the cause and run
> `sudo /usr/lib/linguvate/setup-venv`.

For NVIDIA GPUs, install the `linguvate-cuda` variant of the same package.

### Install from source

```sh
git clone https://github.com/AbuKaram01/Linguvate.git
cd Linguvate
./scripts/install-debian.sh          # Debian / Ubuntu
./scripts/install-arch.sh [--cuda]   # Arch and derivatives
```

```powershell
scripts\install-windows.ps1          # Windows
```

Requires Python 3.10+, GTK 4 and libadwaita 1.5+ (Linux).

### Troubleshooting

**Windows error `0xC000001D` ("illegal instruction") while loading the
translation model.** The llama.cpp library in use was compiled for CPU
instructions that your processor lacks (AVX-512 on an older Intel or AMD
chip). The installer built from this version adapts to the processor. If you
installed from source with `scripts\install-windows.ps1`, the script checks
the downloaded wheel and compiles llama.cpp for your machine when needed
(this needs the Visual Studio Build Tools). To force a particular backend,
set `LINGUVATE_CPU_VARIANT` to `x64`, `sse42`, `sandybridge`, `haswell` or
another name from `llama_cpp\lib\ggml-cpu-*.dll`.

## Usage

```sh
linguvate-gui
```

1. **Download models:** the welcome guide on first launch, or
   *Preferences*.
2. **Video tab:** press **Choose File…** or **Choose Folder…**, set the
   options, then **Start**. For a long job, turn on **Shut down the
   computer when finished**.
3. **Text tab:** paste text or import an image, choose languages,
   translate. The OCR options are in *Preferences → OCR*.

| Setting | Meaning |
|---------|---------|
| Mode | *Transcribe & Translate* (default) or *Transcribe only*. The last choice is remembered |
| Source language | A specific language, or auto-detect |
| Target languages | One or several, for *Transcribe & Translate* |
| Output folder | Next to each input, or one folder mirroring the input tree |
| Shut down when finished | Turns the computer off after the job ends, with a 60-second countdown to cancel. Applies to that job only |
| Forget last choices | *Preferences → Remembered Choices*: the Video and Text tabs go back to their defaults |
| Processing device | `auto` (GPU only if CUDA is found), `cpu`, `gpu` |

**Start over** discards the saved progress of a job and runs it from scratch.

## Documentation

* [ARCHITECTURE.md](ARCHITECTURE.md): how the code is organised
* [SECURITY.md](SECURITY.md): security model and reporting
* [Notice/](Notice/): licenses of third-party components

## Built on

[faster-whisper](https://github.com/SYSTRAN/faster-whisper) ·
[llama-cpp-python](https://github.com/abetlen/llama-cpp-python) ·
[Tesseract](https://github.com/tesseract-ocr/tesseract) ·
[GTK 4](https://gtk.org) · [libadwaita](https://gnome.pages.gitlab.gnome.org/libadwaita/)

## License

AGPL-3.0-or-later — see [LICENSE](LICENSE).
