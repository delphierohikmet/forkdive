# Forkdive

Hold a key, say what you want, and Forkdive does it on your computer: it looks at the screen, moves the mouse, types and opens apps. Windows, Linux and macOS. MIT licence.

- Site: https://forkdive.zers.dev
- Downloads: the Releases page of this repository

The interface and the spoken language are **Turkish** in version 1.0.

## What you need

| System | Requirement |
|---|---|
| Windows | 10 (2004) or 11, x64 |
| Linux | x64, glibc 2.39 or newer, X11 or a Wayland desktop with xdg-desktop-portal |
| macOS | 14 or newer, Apple silicon |

You also need the Codex CLI or Claude Code, installed and signed in with your own account. Forkdive stores no keys.

At the first start Forkdive downloads its speech model once: 190 MB, or 574 MB on Windows and Linux with a Vulkan graphics card and on a Mac.

## Privacy

Speech is turned into text on your computer. Your request, a picture of the screen, the names of open windows and a summary of your last requests go to the model you choose in Settings, through your own Codex or Claude Code account. Screenshots are not saved.

## How it works

| Process | Source | Job |
|---|---|---|
| Interface | `ui-winui/` (WinUI 3) on Windows, `desktop/qtui/` (Qt) elsewhere | The bar and Settings |
| Core | `desktop/forkdive.py --core` | Shortcuts, microphone, speech, marks beside the pointer |
| Engine | `desktop/eyes.py` | Looks at the screen, asks the model, uses the mouse and keyboard |
| Speech | `desktop/speech.cpp` | whisper.cpp in its own process |

`desktop/osal/` holds the code for each system.

- Speak again while it works to change its course.
- Touch the mouse or keyboard and it waits, then goes on from a fresh look at the screen.
- Press Esc twice, or the Stop button, to stop it. On Wayland only the Stop button works, because the desktop does not let apps see your keys.

## Build

Python 3.13, CMake and a C++ compiler. Windows also needs Ninja or Visual Studio, the Vulkan SDK, the .NET 8 SDK and Inno Setup 6. Linux needs the packages in `packaging/apt-build.txt`.

```sh
python -m pip install -r packaging/requirements.txt
python packaging/build.py speech
python packaging/build.py app
python packaging/build.py package
```

The files appear in `dist-app/`. `.github/workflows/build.yml` does the same on all three systems.

## Tests

```sh
python -m unittest discover -s tests
dotnet test ui-winui/Tests/Protocol.Tests.csproj
```

`FORKDIVE_REAL=1` also runs `tests/test_real.py`, which takes over the real mouse and keyboard.

## Website

Node.js 24: `npm ci`, then `npm run build`. The result is in `dist/`.

## Credits

Parts of `desktop/freefall/` come from [Freefall](https://github.com/walidboulanouar/freefall) (MIT, see `desktop/FREEFALL-LICENSE`). Speech recognition is [whisper.cpp](https://github.com/ggml-org/whisper.cpp).
