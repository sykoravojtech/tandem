# Later ideas

Not planned and not built. Kept here so they are not lost.

- **Personas.** Different agents with their own voice and job: one for messages (for example a woman's voice), one main coding assistant (the calm butler voice), and more. Each persona is a prompt, a tool set and a voice.
- **One hotkey.** If the router is good enough, one key replaces the three mode keys: the router picks dictate, ask, control or a persona.
- **Jev as the router.** Test it against the local matcher on the same cases (`bench/router_bench.py`). Needs `OPENROUTER_API_KEY`.
- **Phone app (Flutter, for Android and iOS).** Voice, chat, screenshots of what happens, and approval questions on the phone.
- **More engines.** A Grok live model, ElevenLabs voices, Deepgram or Soniox speech to text. Each one is a single plug-in file.
- **A shared AI gateway.** Send all model calls through one shared AI gateway (self-hosted or for a team) with a live streaming port, so a new user needs no keys of their own.
- **A native Mac app** in place of Hammerspoon, for people who do not want to install it.
- **Work and personal.** One assistant for everything, not two. Every memory carries a tag, work or personal. A profile sets the hours in which it can interrupt and what it can reach; it switches by working hours or by hand.
- **A question queue.** Questions from sessions wait when the person talks or is away. Two levels: now, and later. The Mac card and the phone app are two screens for the same queue; during working hours a question can reach the phone.
- **Interrupt by voice (barge-in).** A real conversation: the person can speak while Tandem talks or works, and Tandem stops and listens. Needs the microphone open during the reply, echo cancelling so Tandem does not hear its own voice, and a rule for what a new sentence does to a running task (stop it, or add to it).
- **End a conversation by voice.** In conversation mode, "okay bye", "that's all" or "stop listening" ends it, with no Esc. A short list of end phrases in the settings, matched on the whole sentence so "bye" inside a longer sentence does not end it.
