# Tandem

A personal voice layer for a Mac. You hold a key and talk. Tandem types your words, answers a question, or controls the Mac. It speaks back, so you read less.

**Watch first:** the 97 second tutorial. GitHub starts it without sound, so click the speaker icon in the player.

https://github.com/user-attachments/assets/2b094421-44c3-442c-973c-8bf5733cd4fc

It never listens by itself. The microphone opens only while you hold a key, after a tap, in a conversation that you started, or for a question that a session asked.

## The two keys

| Key | What it does |
|---|---|
| Right `option` | Speech to text only: your words are typed into the field you are in. No commands, no answers |
| Right `cmd` | Tandem: ask a question or give a command |

- **Hold** the key to talk, and release it.
- **Tap** it, talk, then tap again or press Enter.
- **Double tap** right `cmd` for a conversation: Tandem answers when you pause and then listens again.
- **Esc** cancels and runs nothing.

## Parts

- `tandemd/`: the daemon (Python, aiohttp, port 7411). Engines are plug-ins, one file each: `stt/`, `tts/`, `router/`, `brain/`.
- `hammerspoon/tandem.lua`: the front end. Hotkeys, the pill at the top, the menu bar icon, the card, sounds.
- `bin/`: small commands. `tandem` is the one for people and for other agent sessions. `tandem-to` sends text to a terminal session through `hc`, the CLI of the Herdr terminal (optional).
- `glow/`: the orange glow around the window that Tandem acts on.
- `prompts/`: the rules of the assistant.
- `skills/tandem/`: the Claude Code skill. Other sessions read it to speak, ask, show pages and use the Mac through Tandem.

A command goes: local phrase match, then the Jev router, then Claude Code (Sonnet). Computer control uses the `peekaboo` CLI.

## The `tandem` command

```
tandem say "text"                      speak
tandem ask "question" --show page.html --options "Yes,No,Wait"
                                       speak, show a card, wait, print the answer
tandem do "text"                       a typed command
tandem listen on|off [--until 17:00]   open the microphone for questions, or not
tandem speak on|off [--for 90m]        speak, or show text only
tandem hands                           which session controls the Mac
```

Rules that the code enforces:
- One session at a time controls the Mac. Others are refused until 60 s after its last action.
- When you move the mouse, the control waits. It goes on after a new look at the screen.
- One session at a time speaks or asks. The next one waits.
- Before it sends, deletes, pays or types a password, the assistant asks first.
- A spoken answer to a risky question (merge, deploy, delete, send, pay, publish...) shows on the card for 3 s with Cancel before it counts. A click or typed answer counts at once.

## Setup

1. Install the tools: [Hammerspoon](https://www.hammerspoon.org), `uv`, the `claude` CLI (signed in) and `peekaboo` (`brew install steipete/tap/peekaboo`).
2. Clone or unzip this repo, for example to `~/tandem`.
3. Put this line in `~/.hammerspoon/init.lua`, then reload Hammerspoon:
   `tandem = dofile(os.getenv("HOME") .. "/tandem/hammerspoon/tandem.lua")`
4. Give the permissions that macOS asks for: Microphone, Accessibility and Screen Recording for Hammerspoon and Peekaboo.
5. Put the `tandem` command on your PATH: `ln -s ~/tandem/bin/tandem ~/.local/bin/tandem`.
   For the orange glow, also link the Peekaboo wrapper: `ln -s ~/tandem/glow/peekaboo ~/.local/bin/peekaboo`. `~/.local/bin` must come before Homebrew on your PATH. Build the glow once: `swiftc -O ~/tandem/glow/glow.swift -o ~/tandem/glow/pb-glow`.
6. Give Claude Code the skill, so any session can speak, ask and use the Mac: `ln -s ~/tandem/skills/tandem ~/.claude/skills/tandem`.
7. Open Settings from the menu bar icon. Set your name.

Hammerspoon starts the daemon. The microphone opens only when you press a key.

### Voices and keys

Tandem works with no API key for its voice: the default voice is the Mac voice (`say`). It works, but it sounds flat. **A real voice is much better, and it is worth the five minutes:**

- **Gemini** (recommended, what the author uses, voice "Iapetus"): set `tts.engine` to `gemini` in Settings, and put `GEMINI_API_KEY=...` in a keys file. Set the path of that file in Settings, Advanced (`env_file`). Tandem reads keys by name and never logs them.
- **Another voice service** (ElevenLabs, OpenAI and others): add one file, `tandemd/tts/<name>.py`, with an `Engine` class like `tts/gemini.py`, and pick it in Settings. No other file changes.

Speech to text (your words) uses Gemini Live by default, so it also needs `GEMINI_API_KEY`. With no key, use `stt.engine` `whisper_local`: it runs on the Mac (`brew install whisper-cpp`, one download of about 550 MB, no live text while you speak).

Each person uses their own key. Never share a key in the repo or in chat.

### Screens

The card and the pill show on the main display. The panel width follows the screen: a quarter of a big monitor, 720 px on a laptop. It was built on a 15 inch MacBook and a 49 inch 5120x1440 monitor (see `design/DECISIONS.md`).

Settings live in `~/.config/tandem/config.json`. The local log is `~/.tandem/tandem.db` (SQLite, two weeks, this Mac only).

Tests: `uv run pytest -q tests`.

Later ideas are in `IDEAS.md`. Design decisions are in `design/DECISIONS.md`.

## Credits

- The thinking orb in the pill is our own code (a dotted sphere). The idea comes from [Thinking Orbs](https://thinkingorbs.com) (MIT).
- Computer control uses [Peekaboo](https://github.com/steipete/Peekaboo). The front end runs in [Hammerspoon](https://www.hammerspoon.org).
- The tutorial video uses the [Inter](https://rsms.me/inter/) font (SIL Open Font License) and [Lucide](https://lucide.dev) icons (ISC).

## Licence

MIT. See `LICENSE`.
