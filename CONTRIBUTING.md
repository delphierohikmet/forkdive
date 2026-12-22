# Contributing

Thank you for helping. Small fixes can go straight to a pull request. For anything bigger, open an issue first so we can agree on the direction.

## Build it

You need Python 3.13, CMake and a C++ compiler.

| System | Also needed |
|---|---|
| Windows | Visual Studio Build Tools (C++), Vulkan SDK, .NET 8 SDK, Inno Setup 6 |
| Linux | the packages in `packaging/apt-build.txt`, and `appimagetool` for the AppImage |
| macOS | Xcode command line tools |

```sh
python -m venv .venv                        # then activate it
python -m pip install -r packaging/requirements.txt
python packaging/build.py speech            # whisper.cpp, once
python desktop/forkdive.py                  # Linux and macOS: run from source
python packaging/build.py app               # the app folder
python packaging/build.py package           # the installer, in dist-app/
```

On Windows the interface is a separate WinUI project. Publish it into `desktop/ui`, then run `python desktop/forkdive.py`:

```sh
dotnet publish ui-winui/ForkdiveUI.csproj -c Release -r win-x64 -o desktop/ui
```

## Test it

```sh
python -m unittest discover -s tests
dotnet test ui-winui/Tests/Protocol.Tests.csproj     # Windows
```

These do not touch your mouse, screen or network. `FORKDIVE_REAL=1 python -m unittest tests.test_real` **takes over the real mouse and keyboard** for a few seconds, so run it only when you mean to. Every pull request runs all of it on the three systems, then installs the finished package and opens it.

## Translate it

The interface's words are in `desktop/lang/`, one file per language. Copy `en.json` to your language's two-letter code, translate the values, keep the `{blanks}`, and put the language's own name in `name`. It then appears in Settings. The tests check that no key is missing.

New text in the code goes through `t("key")` (`Lang.T` in C#), with the key added to every file.

## Pull requests

- One change per pull request, with a test when the behaviour changes.
- Say which system and desktop you tried it on.
- Code for one system belongs in `desktop/osal/`. The rest of the code should not need to know where it runs.
- Many comments are still in Turkish. Write new ones in English, and translate the ones you touch.
- The title becomes the line in the release notes, so it follows [Conventional Commits](https://www.conventionalcommits.org):

| Title | Effect |
|---|---|
| `fix: keep the bar on screen after unplugging a monitor` | next patch version, 1.0.**1** |
| `feat: choose the spoken language in Settings` | next minor version, 1.**1**.0 |
| `feat!: …` | next major version |
| `docs:`, `test:`, `ci:`, `refactor:`, `chore:` | no release by itself |

## Releases

Nobody writes a version number or release notes by hand.

1. After each merge a bot updates one open pull request named *chore: release x.y.z*, with the new version and `CHANGELOG.md`.
2. A maintainer merges it when it is time.
3. The build runs on all three systems. If every check passes, the release appears with its notes, installers and checksums. If one fails, nothing is released.

## Security

Do not open a public issue for a security problem. See [SECURITY.md](SECURITY.md).
