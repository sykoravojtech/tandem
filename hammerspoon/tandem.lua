-- Tandem front end: hotkeys, HUD, menu bar and text insertion. The work happens in tandemd (HTTP API).
local M = {}

-- design: design/DECISIONS.md (HUD H1 notch pill with an orb, menu bar M5, canvas L2)
local UV = "/opt/homebrew/bin/uv"
local ACCENT = { red = 1, green = 0.478, blue = 0, alpha = 1 } -- #FF7A00
local PILL_BG = { red = 0.043, green = 0.043, blue = 0.055, alpha = 1 } -- #0B0B0E
local PILL_H, PILL_TOP, ORB, FONT = 36, 10, 22, 13 -- points at scale 1
local HIDE_SECS, FADE = 1.5, 0.15
local DOUBLE_TAP = 0.45 -- seconds between two taps that start a conversation
local ORB_DOTS, ORB_FPS = 60, 15
local MOD_KEYS = { -- modifier-alone specs: key code and flag name
  rightalt = { 61, "alt" }, rightcmd = { 54, "cmd" }, rightctrl = { 62, "ctrl" }, rightshift = { 60, "shift" },
}
local ESC = 53

local dir = debug.getinfo(1, "S").source:sub(2):match("(.*)/hammerspoon/")
local cfgFile = os.getenv("HOME") .. "/.config/tandem/config.json"
local port = (hs.json.read(cfgFile) or {}).port or 7411
local base = "http://127.0.0.1:" .. port
local timers = {}
local function after(secs, fn) -- a one-shot timer that is kept until it fires: an unowned hs.timer is collected and never fires
  local t
  t = hs.timer.doAfter(secs, function() timers[t] = nil; fn() end)
  timers[t] = true
  return t
end
local JSON = { ["Content-Type"] = "application/json" }

local state, mode = "idle", "ask"
local liveOn = false -- a conversation runs: Tandem listens again after each reply
local task, quitting
local cfg = { tap_ms = 300, hotkeys = {}, tts = {} }
local binds, modTap = {}, nil -- hs.hotkey objects and the flagsChanged tap
local hold = { mode = nil, t0 = 0, latched = nil, ignore = false } -- one key at a time

---------------------------------------------------------------- http
local function post(path, body)
  hs.http.asyncPost(base .. path, hs.json.encode(body or {}), JSON, function() end)
end
local function get(path, cb)
  hs.http.asyncGet(base .. path, nil, function(status, body)
    local ok, data = pcall(hs.json.decode, body or "")
    cb(status, status == 200 and ok and data or nil)
  end)
end

---------------------------------------------------------------- menu bar (static icon, redrawn only on a state change)
local bar = hs.menubar.new()
local ICONS = { -- bar heights out of 24; 0 = a dot
  idle = { h = { 0, 0, 0, 0, 0 } }, listening = { h = { 6, 12, 18, 12, 6 }, accent = true },
  working = { h = { 0, 0, 0 }, accent = true }, speaking = { h = { 9, 18, 7, 15, 10 } },
}
local iconCache = {}
local function icon(name)
  if iconCache[name] then return iconCache[name] end
  local spec, S, W = ICONS[name], 18, 2.6
  local n = #spec.h
  local gap = 1.4
  local x0 = (S - (n * W + (n - 1) * gap)) / 2
  local c = hs.canvas.new({ x = 0, y = 0, w = S, h = S })
  for k, hgt in ipairs(spec.h) do
    local hh = math.max(W, hgt / 24 * S)
    c[k] = { type = "rectangle", action = "fill", fillColor = spec.accent and ACCENT or { white = 0, alpha = 1 },
      frame = { x = x0 + (k - 1) * (W + gap), y = (S - hh) / 2, w = W, h = hh },
      roundedRectRadii = { xRadius = W / 2, yRadius = W / 2 } }
  end
  local img = c:imageFromCanvas(); c:delete()
  iconCache[name] = img
  return img
end
local barShown
local function drawBar()
  local name = (state == "idle" and "idle") or (state == "listening" and "listening") or (state == "speaking" and "speaking") or "working"
  if name == barShown then return end
  barShown = name
  bar:setIcon(icon(name), not ICONS[name].accent) -- a template image follows the menu bar color
end
bar:setMenu(function()
  return {
    { title = "Listen", checked = cfg.answer_by_voice ~= false, fn = function()
        cfg.answer_by_voice = cfg.answer_by_voice == false -- nil counts as on
        post("/config", cfg)
      end },
    { title = "Speak", checked = cfg.tts.enabled ~= false, fn = function()
        cfg.tts.enabled = cfg.tts.enabled == false
        post("/config", cfg)
      end },
    { title = "Type a command…", fn = function() M.typeBox(true) end },
    { title = "-" },
    { title = "Settings", fn = function() M.settings() end },
    { title = "Cancel", fn = function() post("/cancel") end },
    { title = "Restart daemon", fn = function() M.restartDaemon() end },
  }
end)

---------------------------------------------------------------- soft sound cues, for closed eyes
-- Pop: it listens. Tink: it stopped listening and works. A faint Tink every 5 s: it still works.
local workTick
local function sound(name, vol)
  if cfg.sounds == false then return end
  M.snd = hs.sound.getByName(name) -- kept in M so it is not collected while it plays
  if M.snd then M.snd:volume(vol):play() end
end
local function cue(from, to)
  if from == to then return end
  if workTick then workTick:stop(); workTick = nil end
  if to == "listening" then sound("Pop", 0.35)
  elseif to == "thinking" then
    if from == "listening" then sound("Tink", 0.3) end
    workTick = hs.timer.doEvery(5, function() sound("Tink", 0.08) end)
  end
end

---------------------------------------------------------------- a bar for a typed command
local typeBox
function M.typeBox(show)
  if typeBox then typeBox:delete(); typeBox = nil end
  if not show then return end
  local f = hs.screen.primaryScreen():frame()
  local w, h = math.min(760, f.w * 0.6), 64
  typeBox = hs.webview.new({ x = f.x + (f.w - w) / 2, y = f.y + f.h * 0.26, w = w, h = h })
  typeBox:windowStyle({ "borderless" }):level(hs.drawing.windowLevels.modalPanel):transparent(true):shadow(true):allowTextEntry(true)
  typeBox:url(base .. "/typebox?t=" .. os.time()):show(FADE)
  hs.focus()
  after(0.15, function() if typeBox and typeBox:hswindow() then typeBox:hswindow():focus() end end)
end

---------------------------------------------------------------- the person's mouse stops the computer control
-- The tap runs only for 10 s after a session acted on the Mac. Events that a program posted carry its pid; a real mouse has 0.
local moved, lastMove, mouseStop = 0, 0, nil
M.mouseTap = hs.eventtap.new({ hs.eventtap.event.types.mouseMoved }, function(ev)
  if ev:getProperty(hs.eventtap.event.properties.eventSourceUnixProcessID) ~= 0 then return false end
  moved = moved + math.abs(ev:getProperty(hs.eventtap.event.properties.mouseEventDeltaX)) + math.abs(ev:getProperty(hs.eventtap.event.properties.mouseEventDeltaY))
  if moved > 80 and hs.timer.secondsSinceEpoch() - lastMove > 0.7 then -- pause the control; it goes on when the mouse is quiet
    moved, lastMove = 0, hs.timer.secondsSinceEpoch()
    post("/hands/moved"); M.watchMouse()
  end
  return false
end)
function M.watchMouse()
  M.mouseTap:start()
  if mouseStop then mouseStop:stop() end
  mouseStop = hs.timer.doAfter(10, function() M.mouseTap:stop() end)
end

---------------------------------------------------------------- HUD: a dark pill at the top center, with an orb
local hud, orb, orbTimer, hideTimer, orbSc
local EVERY_SPACE = { "canJoinAllSpaces", "stationary", "fullScreenAuxiliary" } -- the last one: also over a full-screen app
local view = { state = "idle", label = "", text = "", err = false, ask = false } -- what the pill shows
local pts = {} -- orb dots on a unit sphere (Fibonacci lattice). Own code; the idea comes from Thinking Orbs (https://thinkingorbs.com, MIT)
for k = 1, ORB_DOTS do
  local y = 1 - 2 * (k - 0.5) / ORB_DOTS
  local r, th = math.sqrt(1 - y * y), k * 2.399963
  pts[k] = { r * math.cos(th), y, r * math.sin(th) }
end
local function screen() return M.screen or hs.screen.primaryScreen() end -- all windows go to the main display; M.screen pins another (used by tests)
local function scale()
  return math.min(1.8, math.max(1.0, screen():fullFrame().h / 900))
end
-- One turn of the orb is a loop of n frames. Each frame is drawn once, then kept as an image.
-- measured: 40 live dots at 20 fps cost 37 percent CPU; a kept image costs one blit.
local LOOP = { -- n frames per turn at ORB_FPS, pulses per turn, pulse size
  listening = { n = 60, pulse = 4, amp = 0.10 }, thinking = { n = 21, pulse = 1, amp = 0.04 },
  acting = { n = 9, pulse = 0, amp = 0 }, speaking = { n = 43, pulse = 4, amp = 0.10 },
  asking = { n = 60, pulse = 2, amp = 0.04 }, idle = { n = 60, pulse = 2, amp = 0.04 },
}
local frames = {} -- [state .. scale][k] = image
local function orbFrame(sc, t)
  local st = LOOP[view.state] and view.state or "idle"
  local L = LOOP[st]
  local k = math.floor(t * ORB_FPS) % L.n
  local key = st .. string.format("%.2f", sc)
  frames[key] = frames[key] or {}
  if frames[key][k] then return frames[key][k] end
  local size = ORB * sc * 1.3 -- room for the pulse
  local R, c = ORB * sc / 2, size / 2
  local pulse = 1 + L.amp * math.sin(2 * math.pi * L.pulse * k / L.n)
  local ang = 2 * math.pi * k / L.n
  local ca, sa = math.cos(ang), math.sin(ang)
  local cv = hs.canvas.new({ x = 0, y = 0, w = size, h = size })
  for i, p in ipairs(pts) do
    local x, z = p[1] * ca + p[3] * sa, -p[1] * sa + p[3] * ca
    local depth = (z + 1) / 2
    local hot = st == "speaking" or (st == "listening" and p[2] < -0.15) or (st == "acting" and math.abs(p[2]) < 0.3)
    cv[i] = { type = "circle", action = "fill", center = { x = c + x * R * pulse, y = c + p[2] * R * pulse },
      radius = (0.7 + 0.9 * depth) * sc / 2,
      fillColor = hot and { red = 1, green = 0.478, blue = 0, alpha = 0.35 + 0.65 * depth } or { white = 1, alpha = 0.2 + 0.7 * depth } }
  end
  frames[key][k] = cv:imageFromCanvas(); cv:delete()
  return frames[key][k]
end

local function styled(sc)
  local font = { name = ".AppleSystemUIFont", size = FONT * sc }
  local bold = { name = ".AppleSystemUIFontDemi", size = FONT * sc }
  local out = hs.styledtext.new("")
  if view.label ~= "" then
    out = out .. hs.styledtext.new(view.label .. (view.text ~= "" and "  " or ""), { font = bold, color = { white = 1, alpha = 1 } })
  end
  if view.text ~= "" then
    out = out .. hs.styledtext.new(view.text, { font = font, color = view.err and ACCENT or { white = 1, alpha = 0.82 } })
  end
  if #out > 0 then -- text wider than the pill ends with an ellipsis
    out = out:setStyle({ paragraphStyle = { lineBreak = (view.stream or view.state == "listening") and "truncateHead" or "truncateTail" } }, 1, #out)
  end
  if view.state == "listening" and view.label == "" then out = out .. hs.styledtext.new(" |", { font = font, color = ACCENT }) end
  return out
end

local function answer(yes) -- the approval question: Y or the Yes button, N or Esc or the No button
  view.ask = false
  post("/text", { mode = "control", text = yes and "yes" or "no" })
end

-- Music: Spotify stops while Tandem talks with you, and plays again when the pill closes. Only if it played before.
-- osascript runs as its own process: the first use opens a macOS permission window, and that must not block Tandem.
local talking, musicPaused, musicTask = false, false, nil
local function music(talk)
  if talk == talking then return end
  talking = talk
  if talk == false and not musicPaused then return end
  if not hs.application.get("com.spotify.client") then musicPaused = false; return end -- not running: do not open it
  local function run(script, done) musicTask = hs.task.new("/usr/bin/osascript", done, { "-e", script }); musicTask:start() end
  local function play() musicPaused = false; run('tell application "Spotify" to play', nil) end
  if not talk then return play() end
  run('tell application "Spotify"\nif player state is playing then\npause\nreturn "paused"\nend if\nend tell', function(_, out)
    if (out or ""):find("paused") then musicPaused = true; if not talking then play() end end -- the talk ended before the pause came
  end)
end

local function drawHud()
  local sc = scale()
  local f = screen():frame()
  local txt = styled(sc)
  local tw = math.ceil(hs.drawing.getTextDrawingSize(txt).w) + 2
  tw = math.min(tw, f.w * 0.7) -- the pill grows with the text, up to 70 percent of the screen; longer text gets an ellipsis
  local btn = view.ask and (64 * sc) or 0
  local H = PILL_H * sc
  local W = 10 * sc + ORB * sc + 8 * sc + tw + (view.ask and (10 * sc + 2 * btn + 6 * sc) or 0) + 14 * sc
  if not hud then
    hud = hs.canvas.new({ x = 0, y = 0, w = 10, h = 10 })
    hud:level(hs.canvas.windowLevels.overlay)
    hud:behavior(EVERY_SPACE)
    hud:mouseCallback(function(_, _, id) if id == "yes" then answer(true) elseif id == "no" then answer(false) end end)
  end
  local pad = 30 * sc -- room for the shadow
  hud:frame({ x = f.x + (f.w - W) / 2 - pad, y = f.y + PILL_TOP * sc - pad / 2, w = W + 2 * pad, h = H + 2 * pad })
  local ox, oy = pad, pad / 2
  local els = {
    { type = "rectangle", action = "strokeAndFill", fillColor = PILL_BG, strokeColor = { white = 1, alpha = 0.12 }, strokeWidth = 0.5,
      frame = { x = ox, y = oy, w = W, h = H }, roundedRectRadii = { xRadius = H / 2, yRadius = H / 2 },
      withShadow = true, shadow = { blurRadius = 24, color = { white = 0, alpha = 0.45 }, offset = { h = -8, w = 0 } } },
    { type = "text", text = txt, frame = { x = ox + (10 + ORB + 8) * sc, y = oy + (H - FONT * sc * 1.35) / 2, w = tw, h = FONT * sc * 1.5 },
      textLineBreak = "truncateTail" },
  }
  if view.ask then
    local bx = ox + (10 + ORB + 8) * sc + tw + 10 * sc
    local function button(id, x, label, fill, ink)
      table.insert(els, { id = id, type = "rectangle", action = "fill", fillColor = fill, trackMouseDown = true,
        frame = { x = x, y = oy + 6 * sc, w = btn, h = H - 12 * sc }, roundedRectRadii = { xRadius = (H - 12 * sc) / 2, yRadius = (H - 12 * sc) / 2 } })
      table.insert(els, { type = "text", frame = { x = x, y = oy + (H - FONT * sc * 1.35) / 2, w = btn, h = FONT * sc * 1.5 },
        text = hs.styledtext.new(label, { font = { name = ".AppleSystemUIFontDemi", size = (FONT - 1) * sc }, color = ink,
          paragraphStyle = { alignment = "center" } }) })
    end
    button("yes", bx, "Yes  Y", ACCENT, { white = 0, alpha = 1 })
    button("no", bx + btn + 6 * sc, "No  N", { white = 1, alpha = 0.16 }, { white = 1, alpha = 0.9 })
  end
  hud:replaceElements(els)
  -- The orb has its own small canvas, so the pill with its shadow is not drawn again on each frame.
  local os = ORB * sc * 1.3
  if not orb then
    orb = hs.canvas.new({ x = 0, y = 0, w = 10, h = 10 })
    orb:level(hs.canvas.windowLevels.overlay + 1)
    orb:behavior(EVERY_SPACE)
    orb[1] = { type = "image", imageScaling = "scaleToFit" }
  end
  local hf = hud:frame()
  orb:frame({ x = hf.x + ox + 10 * sc + ORB * sc / 2 - os / 2, y = hf.y + oy + H / 2 - os / 2, w = os, h = os })
  orbSc = sc
  orb[1].image = orbFrame(sc, hs.timer.secondsSinceEpoch())
  -- isShowing() can be true for a window that is not on screen (seen after a fade that never ended): always show
  if hud:isShowing() then hud:show(); orb:show() else hud:show(FADE); orb:show(FADE) end
  if not orbTimer then
    orbTimer = hs.timer.doEvery(1 / ORB_FPS, function() orb[1].image = orbFrame(orbSc, hs.timer.secondsSinceEpoch()) end)
  end
  if hideTimer then hideTimer:stop(); hideTimer = nil end
  if view.state ~= "idle" and (state == "speaking" or mode ~= "dictate") then music(true) end
  if view.state == "idle" and not view.ask then
    hideTimer = hs.timer.doAfter(HIDE_SECS, function()
      music(false)
      if orbTimer then orbTimer:stop(); orbTimer = nil end -- no CPU while the pill is hidden
      -- Delete, not hide: macOS can move an old window to one Space for good, although it asks for all Spaces (seen 2026-12-23:
      -- the voice worked, the pill was drawn on a Space that nobody saw). A new window for each appearance repairs that by itself.
      hud:delete(); orb:delete(); hud, orb = nil, nil
    end)
  end
end

---------------------------------------------------------------- canvas panel (L2: docked to the right edge)
local panel
local function showCanvas(show, size) -- a floating card at the right edge: as tall as its content, never the whole side
  if panel then panel:delete(); panel = nil end
  if not show then return end
  local f = screen():frame()
  local m = 16 * scale()
  local maxH, maxW = f.h - 2 * m, f.w - 2 * m
  -- The width follows the screen: a quarter of a big monitor, the old card on a laptop. wide and full ask for more.
  local function widthFor(sz)
    if sz == "full" then return maxW elseif sz == "wide" then return math.min(maxW, math.max(1000, f.w * 0.33)) end -- a third: most of the screen stays free
    return f.w >= 2560 and f.w * 0.25 or math.min(720, f.w * 0.4)
  end
  local w, fullH = widthFor(size), size == "full"
  local cap, natural = w, 0 -- the widest a page may start; its content width decides the rest
  local function fit(h)
    if fullH then h = maxH end
    panel:frame({ x = f.x + f.w - w - m, y = f.y + m, w = w, h = math.max(120, math.min(maxH, h)) })
  end
  panel = hs.webview.new({ x = f.x + f.w - w - m, y = f.y + m, w = w, h = 200 })
  panel:windowStyle({ "titled", "closable", "resizable", "fullSizeContentView" }):titleVisibility("hidden"):level(hs.drawing.windowLevels.floating):transparent(false):darkMode(false):shadow(true):allowTextEntry(true):alpha(0.93)
  panel:navigationCallback(function(action, wv)
    if action ~= "didFinishNavigation" then return end
    local measure
    measure = function() -- the page of a session can have margins and late layout: measure the whole document, and again
      if panel ~= wv then return end
      -- a page wider than the panel (an animation) widens it, up to 75 percent of the screen; a meta tag can ask for a size
      -- n: the width of the content itself (no wrap that the page did not ask for). A picture or video counts with its own width; a big svg, canvas or iframe has none: no n.
      local js = [[(function(){var m=document.querySelector('meta[name="tandem-size"]');var d=document.documentElement;
        var big=[].some.call(document.querySelectorAll('svg,canvas,iframe'),function(e){return e.getBoundingClientRect().width>d.clientWidth/2});
        var o={h:d.scrollHeight,w:d.scrollWidth,cw:d.clientWidth,size:m&&m.content},old=d.style.width;
        if(!big){d.style.width='max-content';o.n=Math.ceil(d.getBoundingClientRect().width);d.style.width=old}
        return JSON.stringify(o)})()]]
      wv:evaluateJavaScript(js, function(r)
        if panel ~= wv or type(r) ~= "string" then return end
        local ok, p = pcall(hs.json.decode, r)
        if not ok or not p then return end
        if not size and (p.size == "wide" or p.size == "full") then size = p.size; w, fullH = widthFor(size), size == "full"; cap = w end
        if p.n and not fullH then -- the card wraps its content: 460 fits the answer bar
          natural = math.max(natural, p.n + 2)
          local want = math.min(cap, math.max(460, natural))
          if math.abs(want - w) > 1 then w = want; fit((p.h or 160) + 40); after(0.05, measure); return end
        end
        if p.w and p.cw and p.w > p.cw then w = math.min(math.max(w, w + p.w - p.cw + 8), math.max(w, math.min(maxW, f.w * 0.75))); cap, natural = math.max(cap, w), w end
        fit((p.h or 160) + 40)
      end)
    end
    measure(); after(0.4, measure); after(1.2, measure)
  end)
  panel:url(base .. "/canvas?t=" .. os.time()):show(FADE)
end

---------------------------------------------------------------- text insertion
local function insert(text)
  local old = hs.pasteboard.getContents()
  hs.pasteboard.setContents(text)
  hs.eventtap.keyStroke({ "cmd" }, "v", 0)
  after(0.5, function() if old then hs.pasteboard.setContents(old) end end)
end

---------------------------------------------------------------- events
-- The reply appears word by word, at about the pace of the voice.
-- shortcut: the pace is a fixed guess (the voice engine reports no timing); upgrade when an engine sends word times.
local WORD_SECS, VOICE_DELAY, reveal = 0.33, 0.9, nil
local function stopReveal(finish)
  if not reveal then return end
  reveal.timer:stop()
  if finish then view.text = table.concat(reveal.words, " ") end
  reveal = nil
end
local function startReveal(text)
  stopReveal()
  local spoken = cfg.tts and cfg.tts.enabled
  local words = hs.fnutils.split(text, " ")
  reveal = { words = words, n = 0 }
  view.stream, view.text = true, ""
  local function tick()
    if not reveal then return end
    reveal.n = reveal.n + 1
    view.text = table.concat(reveal.words, " ", 1, math.min(reveal.n, #reveal.words))
    drawHud()
    if reveal.n >= #reveal.words then reveal = nil else reveal.timer = hs.timer.doAfter(spoken and WORD_SECS or 0.03, tick) end
  end
  reveal.timer = hs.timer.doAfter(spoken and VOICE_DELAY or 0, tick)
end

local function onEvent(e)
  if e.type == "state" then
    cue(state, e.state)
    state = e.state; mode = e.mode or mode
    view.state = state
    liveOn = e.live or false
    if state ~= "listening" then hold.latched = nil end -- the daemon can stop by itself (time limit)
    if state == "listening" or state == "thinking" then stopReveal(); view.stream = false end
    if state == "idle" then stopReveal(true) end -- the voice ended: show the rest at once
    if state == "listening" then view.label, view.text, view.err, view.ask = (mode == "answer" and "Your answer") or (mode == "dictate" and "Dictation") or (liveOn and "Conversation") or "Listening", (mode == "answer" and "Speak, then pause") or (mode == "dictate" and "Your words are typed where you are") or (liveOn and "I answer when you pause") or "Say a command", false, false -- right Option only types: no "command"
    elseif state == "thinking" then view.label, view.text, view.ask = "Thinking", "", false
    elseif state == "idle" and view.ask then view.state = "asking" end
    drawBar(); drawHud()
  elseif e.type == "partial" or e.type == "final" then
    if (e.text or "") ~= "" then view.label, view.text = "", e.text; drawHud() end
  elseif e.type == "status" then
    view.state, view.label, view.text = "acting", e.text or "", ""; drawHud()
  elseif e.type == "reply" then
    if (e.text or "") == "" then view.state, view.label, view.text = "idle", "Done", ""; drawHud() -- a fast command has no words
    else view.label, view.err = "", false; startReveal(e.text) end
  elseif e.type == "question" then
    view.label, view.err, view.ask = "", false, true; startReveal(e.text or "")
  elseif e.type == "heard" then -- a spoken answer to a risky question: it counts in 3 s unless Cancel on the card
    stopReveal(); view.stream, view.ask = false, false
    view.state, view.label, view.text = "idle", "Heard", '"' .. (e.text or "") .. '"  Cancel on the card'; drawHud()
  elseif e.type == "answered" then -- a click or typed answer on the card: stop the word stream, show the answer
    stopReveal(); view.stream, view.ask = false, false
    view.state, view.label, view.text = "idle", "Your answer", e.text or ""; drawHud()
  elseif e.type == "error" then
    view.label, view.text, view.err = "", e.text or "error", true; drawHud()
  elseif e.type == "insert" then
    insert(e.text)
  elseif e.type == "canvas" then
    showCanvas(e.show, e.size)
  elseif e.type == "typebox" then
    M.typeBox(e.show)
  elseif e.type == "hands" then
    M.watchMouse()
  elseif e.type == "config" then
    M.loadConfig()
  end
end

local boot = "" -- the daemon run that `since` counts in
local since = 0 -- set from /health at start, so old events are never replayed (no old text pasted again)
local pollGen, lastPoll = 0, nil
local function poll(gen)
  if not gen then pollGen = pollGen + 1; gen = pollGen end -- a new chain ends the older one
  lastPoll = hs.timer.secondsSinceEpoch()
  get("/events?since=" .. since .. "&boot=" .. boot, function(status, data)
    if gen ~= pollGen then return end
    lastPoll = hs.timer.secondsSinceEpoch()
    if not data then
      if state ~= "idle" then pcall(onEvent, { type = "state", state = "idle" }) end -- the daemon died: its voice stopped, so the pill stops too
      if not task then M.ensureDaemon() end -- a daemon that we did not start has gone away
      return after(1, function() poll(gen) end)
    end
    if data.boot ~= boot then boot, since = data.boot, 0; M.loadConfig() end -- the daemon restarted: its events count from 1 again
    for _, e in ipairs(data.events) do
      since = math.max(since, e.id)
      local ok, err = pcall(onEvent, e) -- one bad event must not stop the loop
      if not ok then print("tandem: event error: " .. tostring(err)) end
    end
    poll(gen)
  end)
end
-- The chain above dies when one callback is lost (seen 2026-12-21: voice worked, nothing was drawn). A request ends in 25 s at most.
M.pollGuard = hs.timer.doEvery(10, function()
  if lastPoll and hs.timer.secondsSinceEpoch() - lastPoll > 40 then print("tandem: the event reader stopped, start it again"); poll() end
end)

---------------------------------------------------------------- hotkeys
local function press(m)
  if hold.mode and MOD_KEYS[cfg.hotkeys[hold.mode]] and not MOD_KEYS[cfg.hotkeys[m]] then
    hold.mode = nil -- the daemon replaces the old mode on /start
  end
  if hold.mode then return end
  local now = hs.timer.secondsSinceEpoch()
  if liveOn then -- a tap ends a conversation
    hold.latched = nil; hold.mode = m; hold.ignore = true
    return post("/stop")
  end
  if hold.latched == m and m ~= "dictate" and now - hold.t0 < DOUBLE_TAP then -- double tap: a conversation
    hold.latched = nil; hold.mode = m; hold.ignore = true
    return post("/start", { mode = m, live = true })
  end
  if hold.latched == m then -- second tap of a toggle: stop
    hold.latched = nil; hold.mode = m; hold.ignore = true
    return post("/stop")
  end
  hold.latched = nil
  hold.mode, hold.t0, hold.ignore = m, hs.timer.secondsSinceEpoch(), false
  post("/start", { mode = m })
end

local function release(m)
  if hold.mode ~= m then return end
  local ignore, ms = hold.ignore, (hs.timer.secondsSinceEpoch() - hold.t0) * 1000
  hold.mode = nil
  if ignore then return end
  if ms > cfg.tap_ms then post("/stop") else hold.latched = m end
end

local function bind()
  for _, b in ipairs(binds) do b:delete() end
  binds, hold.mode, hold.latched = {}, nil, nil
  local mods = {} -- key code -> { mode, flag }
  for m, spec in pairs(cfg.hotkeys) do
    if MOD_KEYS[spec] then
      mods[MOD_KEYS[spec][1]] = { m, MOD_KEYS[spec][2] }
    else
      local parts = hs.fnutils.split(spec, "+")
      local key = table.remove(parts)
      table.insert(binds, hs.hotkey.bind(parts, key, function() press(m) end, function() release(m) end))
    end
  end
  if modTap then modTap:stop() end
  modTap = hs.eventtap.new({ hs.eventtap.event.types.flagsChanged }, function(ev)
    local k = mods[ev:getKeyCode()]
    if not k then return false end
    if ev:getFlags()[k[2]] then press(k[1]) else release(k[1]) end
    return false
  end):start()
end

-- Escape cancels; any key typed while a modifier-alone hotkey is down means "used as a modifier"
M.keyTap = hs.eventtap.new({ hs.eventtap.event.types.keyDown }, function(ev)
  local code = ev:getKeyCode()
  if view.ask and (code == 16 or code == 45 or code == ESC) then -- Y, N, Esc
    answer(code == 16)
    return true
  end
  if (code == 36 or code == 76) and hold.latched and state == "listening" then -- Enter ends a tap-started listening
    hold.latched = nil; post("/stop")
    return true
  end
  if code == ESC and state ~= "idle" then
    post("/cancel"); hold.latched = nil
    return true
  end
  if code == ESC and panel then
    showCanvas(false)
    return true
  end
  if hold.mode and not hold.ignore and MOD_KEYS[cfg.hotkeys[hold.mode]] then
    hold.ignore = true; hold.latched = nil
    post("/cancel")
  end
  return false
end):start()

function M.loadConfig()
  get("/config", function(_, c)
    if c then cfg = c; bind() end
  end)
end

---------------------------------------------------------------- daemon
local startDaemon
startDaemon = function()
  task = hs.task.new(UV, function()
    task = nil
    if not quitting then after(2, startDaemon) end
  end, { "run", "--project", dir, "python", "-m", "tandemd.server" })
  task:setWorkingDirectory(dir)
  task:start()
end
local reloading -- one save can fire several events; several reloads at once left the front end deaf (seen twice)
M.watcher = hs.pathwatcher.new(dir .. "/hammerspoon", function()
  if reloading then return end
  reloading = true
  -- a reload restarts the daemon and drops an open question: wait until no card is open and Tandem is idle
  local function tryReload()
    if panel or state ~= "idle" then print("tandem: code changed, reload waits for the card to close"); M.reloadTimer = hs.timer.doAfter(3, tryReload)
    else hs.reload() end
  end
  M.reloadTimer = hs.timer.doAfter(1, tryReload) -- kept in M: a timer with no owner is collected before it fires
end):start() -- reload when this file changes

function M.restartDaemon()
  if task then task:terminate() else startDaemon() end -- the exit callback starts it again
end

local function waitThenRun(tries)
  get("/health", function(status, data)
    if status == 200 then since, boot = data and data.last_event or 0, data and data.boot or ""; M.loadConfig(); poll()
    elseif tries > 0 then after(0.5, function() waitThenRun(tries - 1) end)
    else hs.alert.show("Tandem: the daemon did not start") end
  end)
end

local settingsWin
function M.settings() -- sidebar panes; the page draws its own top area, so the window has no see-through title bar
  if settingsWin then settingsWin:delete() end
  local f = screen():frame()
  local W, H = 860, 640
  settingsWin = hs.webview.new({ x = f.x + (f.w - W) / 2, y = f.y + (f.h - H) / 2, w = W, h = H })
  settingsWin:windowStyle({ "titled", "closable", "fullSizeContentView" }):windowTitle("Tandem Settings")
  settingsWin:titleVisibility("hidden"):allowTextEntry(true):closeOnEscape(true):transparent(false)
  settingsWin:url(base .. "/settings?t=" .. os.time()):show():bringToFront(true)
  local w = settingsWin:hswindow()
  if w then w:focus() end
end

function M.ensureDaemon()
  get("/health", function(status) if status ~= 200 and not task then startDaemon() end end)
end

get("/health", function(status)
  if status ~= 200 then startDaemon() end
  waitThenRun(40)
end)
drawBar()

return M
