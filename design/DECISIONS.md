# Tandem design decisions

Accent color: orange `rgb(255,122,0)` (`#FF7A00`). Use one accent everywhere.

## Screen scale (important)

Built on a 15 inch MacBook and a 49 inch 5120x1440 monitor.
Scale every overlay size with the height of the screen that holds the target.

    scale = clamp(screenHeightPoints / 900, 1.0, 1.8)

The 15 inch MacBook gives 1.0. The 49 inch monitor gives 1.6.
The glow and the cursor halo already do this (`glow/glow.swift`).
The HUD must use the same formula. Show the HUD on the screen that holds the mouse.

## Window glow: G2 (breathing aura), done in `glow/glow.swift`

- No border line. Soft light outside the window edge only. The inside stays clear.
- Two layers: blur 26 x scale at alpha 0.62, and blur 72 x scale at alpha 0.30.
- Corner radius 12 pt.
- Breathing: opacity 0.4 to 1.0, 1.3 s each way (2.6 s cycle), ease in and out.
- Level: status bar. Ignores mouse. Visible on all spaces.
- Stays 4 s after the last Peekaboo action. Exits after 60 s with no activity.

## Cursor: C1 (halo), done in `glow/glow.swift`

- Radial gradient, 70 pt x scale. Alpha 0.6 at the center, 0.28 at 55 percent, 0 at the edge.
- Same breathing as the glow. Level: screen saver. Follows the pointer at 60 Hz.
- No click ripple.

## HUD: H1 (notch pill) with an orb icon

- Position: top center of the active screen, 10 pt x scale below the top edge.
- Shape: dark capsule `#0B0B0E`, fully rounded, height 36 pt x scale, padding 7 pt 14 pt 7 pt 10 pt.
  Shadow `0 8 24 rgba(0,0,0,.45)` and a 0.5 pt white ring at 12 percent.
- One line: orb (22 pt x scale), label (600 weight), then text. Font 13 pt x scale.
  Text is cut with an ellipsis at 230 pt x scale. The approval pill grows to fit.
- Orb: dotted sphere of 150 points. The dots are white. The top dots turn accent while listening.
- The pill fades in and out in 150 ms. It hides 1.5 s after the last state ends.

| State | Orb | Text |
|---|---|---|
| Listening | Pulses with the voice level. Top dots are accent. | "Listening" and "Say a command" |
| Live transcript | Same as listening. | The words as they arrive, accent caret |
| Thinking | Slow pulse, 0.7 turn/s. | "Thinking" with a light shimmer |
| Acting | Fast spin, 1.7 turn/s, accent band. | "Step 2 of 4" and the action, for example "Clicking Send in Slack" |
| Spoken reply | All dots accent, pulsing. | The reply text |
| Approval | Calm orb. | The question, then a Yes button (accent) and a No button (gray) with key hints Y and N |

- Approval waits for the key. Y or the Yes button approves. N, Esc or the No button denies.
- If the Orb uses too much CPU, draw 30 frames per second, or use a static frame when the pill is hidden.
- The SwiftUI package of [Thinking Orbs](https://thinkingorbs.com) (MIT) can replace the custom orb.

## Menu bar icon: static bars (M5)

- The icon never animates. The app redraws it only when the state changes. This saves CPU and RAM.
- Size 18 pt. Five bars of 2.6 pt width. Template image when idle. Accent color in the active states.

| State | Look |
|---|---|
| Idle | Five dots, system color |
| Listening | Even waveform, heights 6, 12, 18, 12, 6 (of 24), accent |
| Working | Three dots in a row, accent |
| Speaking | Uneven waveform, heights 9, 18, 7, 15, 10, system color |

## Settings window: S1 (sidebar panes)

- Window width 640 pt, height 430 pt, title "Tandem Settings". Sidebar 140 pt. Fields match the daemon config.
- Panes in this order, with these rows:
  - General: your name, speak replies (toggle, on).
  - Speech: speech engine (Gemini Live, Apple, Whisper), language.
  - Voice: voice engine, voice name, voice style, voice model.
  - Brain: router (local or off), router threshold (slider), Claude model, effort.
  - Hotkeys: Dictate (hold Right Option), Ask (Right Option and Space), Control (Right Option and C), tap time in ms.
  - Advanced: env file path with a "Show in Finder" button. API keys live in the env file, not in the window.
- Controls: iOS-style toggle, 34 x 20 pt, accent when on. Grouped white rows on a light gray window.
- Hotkey cells show key caps. A click starts recording a new key.

## Live canvas: L2 (side panel)

- Docked to the right edge of the active screen. Width 48 percent on the 15 inch screen. On the 49 inch screen, use 1100 pt x 1.0, so it stays readable.
- Full height. Light frosted panel `rgba(250,250,252,.92)` with blur 18, left shadow.
- The desktop stays visible. Esc closes it. The hint "Esc to close" shows at the bottom right.
- Content: title (14 pt, 650 weight), subtitle, chart (bars grow in 1.2 s, the last bar is accent), rows with figures.
- While Claude still adds content, show a small orb (16 pt) and "Claude is still adding details".
