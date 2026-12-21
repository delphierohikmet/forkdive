# Roadmap

What is planned, in order of importance. It has no dates. Want to take something? Open an issue or say so in an existing one, so that two people do not do the same work.

**Good first task** marks work that needs little knowledge of the rest of the code.

## Now: more people can use it

- [ ] **Interface in English, then other languages.** All text is Turkish and sits in the code today: `ui-winui/`, `desktop/qtui/`, `desktop/forkdive.py`, `desktop/prefs.py`. Move it to one file per language.
- [ ] **Speech in other languages.** Whisper supports them, but `desktop/live.py` and `desktop/speech.cpp` ask for Turkish. Add a language choice to Settings and answer in the same language.
- [ ] **Signed installers** for Windows and macOS, so the warnings go away. This needs paid certificates.
- [ ] **Reports from real desktops.** GNOME, KDE, Sway, Hyprland, several monitors, fractional scaling. *Good first task: try it and open an issue with what you saw.*
- [ ] **Updates from inside the app**, or at least a note that a new version exists.

## Next: safer and more reliable

- [ ] **Ask before risky actions.** Sending, buying and deleting depend on the model's own judgement today. Show the action and wait for a yes.
- [ ] **Check each action.** Compare the screen before and after, and tell the model when a click did nothing.
- [ ] **Continue interrupted work** after a crash or a restart.
- [ ] **Stop key on Wayland**, through the GlobalShortcuts portal.
- [ ] **Browser tabs on Linux** through AT-SPI. Windows and macOS already read their names.
- [ ] **A test set of everyday requests** with a score, so that a change can be judged by more than one person's impression.

## Later

- [ ] More models, including ones that run on your own computer.
- [ ] Packages: winget, Homebrew, Flathub, AUR. *Good first task, one package each.*
- [ ] Intel Macs, and ARM on Windows and Linux.
- [ ] Spoken answers.
- [ ] Drawing on the screen to show where something is, for people who want to learn instead of having it done.

## Not planned

- A Forkdive account, a server in the middle or telemetry.
- Storing API keys.
- Getting around CAPTCHAs, anti-cheat systems or other protection.
