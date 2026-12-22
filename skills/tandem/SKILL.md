---
name: tandem
description: Use when a session wants to speak to the user, ask them a question by voice, show them a page in the side panel, or control the Mac with Peekaboo while other sessions run. Triggers - "tell me by voice", "ask me out loud", "show it in the panel", "voice on", "voice off", a leader session that needs a decision from the user.
---

# tandem

Tandem is the user's voice layer on this Mac: Claude Code is the brain, Tandem is the voice, the eyes and the hands. A session uses it through one command, `tandem`. The user wants less reading: speak when a short sentence is enough.

## Commands

- `TANDEM_FROM="<your session name>" tandem say "text"`: speak one or two short sentences.
- `TANDEM_FROM="<your session name>" tandem ask "question" --show /abs/page.html`: speak a question, show a card, wait, then print the answer. Exit 1 means the user cancelled. Use a Bash timeout of 600000 ms.
- `tandem show /abs/path/page.html`: show a page in the side panel. `tandem hide` closes it, but not while a question card is open (`--force` closes it anyway).
- `TANDEM_FROM="<your session name>" tandem do "close System Settings"`: hand a task on the Mac to Tandem. Use a Bash timeout of 300000 ms.
- `tandem voice on|off`, `tandem listen on|off [--until 17:00]`, `tandem speak on|off [--for 90m]`: the user's switches. Run these only when the user asks.
- `tandem hands`: show which session controls the Mac.

## The panel

- Its width follows the screen: a quarter of a big monitor, 720 px on a laptop. A page wider than that widens the panel by itself, up to 75 percent of the screen.
- For an explainer that needs room, add `--size wide` (a third of the screen) or `--size full` (the whole screen) to `tandem show` or `tandem ask --show`, or put `<meta name="tandem-size" content="wide">` in the page. Leave the flag out for a normal card.
- Relative links, images and videos load from the page's own folder. A link to another page in that folder opens in the panel, with a Back button (and Cmd+[). A local file outside the folder and a web link open in the browser.
- Only the card page has the answer buttons and the number keys. A page that the user opened from a link cannot answer the question.

## Rules

1. Exit code 2 from `say` or `ask` means voice is off. Use text, and do not turn voice on yourself.
2. Speak only what needs the user now: a decision, a blocker, or a finished task they wait for. Do not speak status.
3. Spoken text is plain: no markdown, no ids, no paths, at most two sentences. Put details in the panel or in text.
4. Anything that needs an answer is ONE call: `tandem ask "question" --show /abs/page.html`. The card shows what the question is about (what the pull request does, the files, the options), Tandem waits for the answer, and the card closes. Never use `tandem say` for something the user must decide: it does not wait and shows nothing. Tandem refuses a `say` text that holds a question mark (exit code 2). Ask one question at a time.
   - Every pull request, issue, page or file that the card names is a link: `<a href="https://...">`.
   - Add `--options "Yes,No,Wait"` when the answers are not yes and no. The card shows one button per option and a text box, so the user can answer with a click, a key (1, 2, 3), typed text or their voice. The printed answer is the button text, the typed text or the spoken words.
   - If the user answers you in your terminal while the question is open, the question and the card close by themselves.
5. A spoken yes can be misheard. When the question or its options name a risky act (merge, deploy, delete, send, pay, publish, push, release), Tandem shows a spoken answer on the card for 3 s with Cancel before it returns it; put the act in the question so this check runs. Never merge, delete, send or pay on a spoken answer alone. Read the answer back in text and let the user confirm there.
6. The user does not see their spoken answer in your terminal: it is only the output of the command. Start your next reply with what you heard, as a quote (`You said: "..."`), so they can catch a wrong or cut answer.
7. The answer is free text. Handle "no", "wait", "show me" and unclear answers. If it is unclear, ask once more, then use text.

## Many sessions (optional)

If one session leads others (for example an "overwatch" leader), only the leader speaks, with `TANDEM_FROM="<leader name>"`. Tandem starts each sentence with "<name> here.", so do not say your name yourself. Followers report to the leader in text. A setting (`lines` in the config) lets the user talk to the leader directly: a command that starts with its name goes to it.

## During the user's calls

When the user says they are in a call, nothing may interrupt them.
1. Run `tandem voice off` (speaking and listening stop).
2. If a macOS Shortcut named "Call focus on" exists, run `shortcuts run "Call focus on"` (Do Not Disturb). If the terminal app plays sounds (Herdr: `sounds.enabled` in `~/.config/herdr-app/settings.json`), turn them off.
3. Send no `tandem ask` and no `tandem show`. Queue decisions in text.
4. When they say the call is over, undo step 2 (`shortcuts run "Call focus off"`, sounds on), run `tandem voice on`, then ask the queued questions one at a time.

## Control of the Mac

You can do anything on the Mac that Tandem can: open and close apps, click, type, read a window, change a setting.

- **Default: hand the task to Tandem** with `tandem do`. Tandem does it with its own tools, shows the orange glow, and prints its reply. Give one clear task per call, in plain words.
- Tandem asks the user itself before it sends, deletes, pays or types a password. The output then starts with "Tandem asks you to approve first".
- **Direct Peekaboo** (`peekaboo see`, `click`, `type`) is for long, exact work where you need each step. Only one session at a time may act: exit code 75 means another session has the control, or the user moved the mouse ("paused"). Wait, look again with `peekaboo see`, then go on. Never call the real binary to go around it.
- Browser work that can run in a Chrome tab does not need the Mac control. Use Claude in Chrome for that, so sessions can work in parallel.

## Memory

Tandem's own assistant (right `cmd`) reads what sessions said through `tandem say` and `tandem ask`, and the user's answers. It does not see your chat. Say enough in the sentence itself that it makes sense alone.
