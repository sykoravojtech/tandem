// pb-glow: draws a soft, breathing orange glow around the window Peekaboo is working on.
// Reads ~/.peekaboo/glow-target ("app:<name>", "pid:<n>" or "wid:<n>"); shows the glow while
// that file was touched in the last 4 s, and exits after 60 s with no activity.
import AppKit

let statePath = NSHomeDirectory() + "/.peekaboo/glow-target"
let orange = NSColor(red: 1.0, green: 0.48, blue: 0.0, alpha: 1.0)

func targetFrame(_ spec: String) -> CGRect? {
    let parts = spec.split(separator: ":", maxSplits: 1).map(String.init)
    guard parts.count == 2 else { return nil }
    let (kind, value) = (parts[0], parts[1].trimmingCharacters(in: .whitespacesAndNewlines))
    var pid: pid_t? = nil
    var wid: Int? = nil
    switch kind {
    case "pid": pid = pid_t(value)
    case "wid": wid = Int(value)
    default:
        let v = value.lowercased()
        pid = NSWorkspace.shared.runningApplications.first {
            $0.localizedName?.lowercased() == v || $0.bundleIdentifier?.lowercased() == v
        }?.processIdentifier
            ?? NSWorkspace.shared.frontmostApplication?.processIdentifier
    }
    guard let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
        as? [[String: Any]] else { return nil }
    // List is front to back. Prefer a titled window: popups (an address bar dropdown) have no title.
    var untitled: CGRect? = nil
    for w in list {
        guard (w[kCGWindowLayer as String] as? Int) == 0,
              let b = w[kCGWindowBounds as String] as? [String: CGFloat],
              let r = CGRect(dictionaryRepresentation: b as CFDictionary),
              r.width > 120, r.height > 120 else { continue }
        if let wid, (w[kCGWindowNumber as String] as? Int) == wid { return r }
        if let pid, (w[kCGWindowOwnerPID as String] as? pid_t) == pid {
            if !((w[kCGWindowName as String] as? String) ?? "").isEmpty { return r }
            if untitled == nil { untitled = r }
        }
    }
    return untitled
}

// Size scale: 1.0 on a 15 inch MacBook (about 900 pt tall), up to 1.8 on a 49 inch ultrawide.
func scale(at p: NSPoint) -> CGFloat {
    let sc = NSScreen.screens.first { $0.frame.contains(p) } ?? NSScreen.main
    return min(max((sc?.frame.height ?? 900) / 900, 1), 1.8)
}

func breathe(_ layer: CALayer?) {
    guard let layer, layer.animation(forKey: "breathe") == nil else { return }
    let a = CABasicAnimation(keyPath: "opacity")
    a.fromValue = 0.75; a.toValue = 1.0; a.duration = 1.3
    a.autoreverses = true; a.repeatCount = .infinity
    a.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
    layer.add(a, forKey: "breathe")
}

func overlayWindow(level: NSWindow.Level) -> NSWindow {
    let w = NSWindow(contentRect: .zero, styleMask: .borderless, backing: .buffered, defer: false)
    w.isOpaque = false
    w.backgroundColor = .clear
    w.hasShadow = false
    w.ignoresMouseEvents = true
    w.level = level
    w.collectionBehavior = [.canJoinAllSpaces, .stationary, .fullScreenAuxiliary, .ignoresCycle]
    return w
}

// Draws only the soft light outside the window edge: two shadow layers, then the inside is cleared.
final class GlowView: NSView {
    var s: CGFloat = 1 { didSet { if s != oldValue { needsDisplay = true } } }
    var pad: CGFloat { (72 * s * 1.1).rounded() }
    override init(frame: NSRect) { super.init(frame: frame); wantsLayer = true; layerContentsRedrawPolicy = .duringViewResize }
    required init?(coder: NSCoder) { fatalError() }
    override func draw(_ dirty: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let path = CGPath(roundedRect: bounds.insetBy(dx: pad, dy: pad), cornerWidth: 12, cornerHeight: 12, transform: nil)
        ctx.saveGState()
        ctx.setFillColor(orange.cgColor)
        for (blur, alpha) in [(72 * s, 0.55), (30 * s, 0.9), (12 * s, 1.0), (12 * s, 1.0)] {
            ctx.setShadow(offset: .zero, blur: blur, color: orange.withAlphaComponent(alpha).cgColor)
            ctx.addPath(path); ctx.fillPath()
        }
        ctx.setShadow(offset: .zero, blur: 0, color: nil)
        ctx.setBlendMode(.clear)
        ctx.addPath(path); ctx.fillPath()
        ctx.setBlendMode(.normal)  // a solid line on the edge, so the window reads as selected at a glance
        ctx.setStrokeColor(orange.cgColor); ctx.setLineWidth(3 * s)
        ctx.addPath(path); ctx.strokePath()
        ctx.restoreGState()
    }
}

final class Glow {
    let window = overlayWindow(level: .statusBar)
    let view = GlowView(frame: .zero)
    init() { window.contentView = view }
    func show(cg r: CGRect) {
        // CG uses a top-left origin on the primary display; AppKit uses bottom-left.
        let mainH = NSScreen.screens.first?.frame.height ?? 0
        view.s = scale(at: NSPoint(x: r.midX, y: mainH - r.midY))
        let pad = view.pad
        let ns = CGRect(x: r.minX - pad, y: mainH - r.maxY - pad, width: r.width + 2 * pad, height: r.height + 2 * pad)
        if window.frame != ns { window.setFrame(ns, display: true); view.needsDisplay = true }
        if !window.isVisible { window.orderFrontRegardless() }
        breathe(view.layer)
    }
    func hide() { if window.isVisible { window.orderOut(nil) } }
}

// A soft orange halo that follows the mouse cursor while the glow is active.
final class CursorRing {
    let window = overlayWindow(level: .screenSaver)
    let halo = CAGradientLayer()
    var size: CGFloat = 0
    init() {
        halo.type = .radial
        halo.startPoint = CGPoint(x: 0.5, y: 0.5)
        halo.endPoint = CGPoint(x: 1, y: 1)
        halo.colors = [0.6, 0.28, 0.0].map { orange.withAlphaComponent($0).cgColor }
        halo.locations = [0, 0.55, 1]
        let v = NSView()
        v.wantsLayer = true
        v.layer!.addSublayer(halo)
        window.contentView = v
    }
    func update(active: Bool) {
        guard active else { if window.isVisible { window.orderOut(nil) }; trail.hide(); return }
        let m = NSEvent.mouseLocation
        let want = (70 * scale(at: m)).rounded()
        if want != size {
            size = want
            window.setContentSize(NSSize(width: size, height: size))
            halo.frame = CGRect(x: 0, y: 0, width: size, height: size)
        }
        window.setFrameOrigin(NSPoint(x: m.x - size / 2, y: m.y - size / 2))
        if !window.isVisible { window.orderFrontRegardless() }
        breathe(halo)
        trail.update(m, size: size)
    }
}

// A short fading trail behind the cursor: 8 dots at older cursor positions. It runs only while the glow is active.
final class Trail {
    var dots: [(NSWindow, CAGradientLayer)] = []
    var past: [NSPoint] = []
    init() {
        for _ in 0..<8 {
            let w = overlayWindow(level: .screenSaver)
            let g = CAGradientLayer()
            g.type = .radial
            g.startPoint = CGPoint(x: 0.5, y: 0.5); g.endPoint = CGPoint(x: 1, y: 1)
            g.colors = [0.55, 0.2, 0.0].map { orange.withAlphaComponent($0).cgColor }
            let v = NSView(); v.wantsLayer = true; v.layer!.addSublayer(g)
            w.contentView = v
            dots.append((w, g))
        }
    }
    func hide() { for (w, _) in dots where w.isVisible { w.orderOut(nil) }; past.removeAll() }
    func update(_ m: NSPoint, size: CGFloat) {
        past.insert(m, at: 0)
        if past.count > 33 { past.removeLast() }
        for (i, (w, g)) in dots.enumerated() {
            let k = (i + 1) * 4  // 4 frames (about 65 ms) between dots
            guard k < past.count, hypot(past[k].x - m.x, past[k].y - m.y) > 6 else { if w.isVisible { w.orderOut(nil) }; continue }
            let d = (size * (0.62 - 0.055 * CGFloat(i))).rounded()
            if w.frame.width != d { w.setContentSize(NSSize(width: d, height: d)); g.frame = CGRect(x: 0, y: 0, width: d, height: d) }
            w.alphaValue = 1 - CGFloat(i) / 9
            w.setFrameOrigin(NSPoint(x: past[k].x - d / 2, y: past[k].y - d / 2))
            if !w.isVisible { w.orderFrontRegardless() }
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let glow = Glow()
let trail = Trail()
let ring = CursorRing()
var lastActive = Date()
var active = false

Timer.scheduledTimer(withTimeInterval: 1.0 / 60, repeats: true) { _ in ring.update(active: active) }

Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { _ in
    let attrs = try? FileManager.default.attributesOfItem(atPath: statePath)
    let mtime = attrs?[.modificationDate] as? Date ?? .distantPast
    if Date().timeIntervalSince(mtime) < 4,
       let spec = try? String(contentsOfFile: statePath, encoding: .utf8),
       let r = targetFrame(spec) {
        glow.show(cg: r)
        active = true
        lastActive = Date()
    } else {
        glow.hide()
        active = false
        if Date().timeIntervalSince(lastActive) > 60 { exit(0) }
    }
}
app.run()
