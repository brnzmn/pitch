import Cocoa
setlinebuf(stdout)
func a(_ e: AXUIElement, _ k: String) -> AnyObject? { var v: AnyObject?; AXUIElementCopyAttributeValue(e, k as CFString, &v); return v }
func s(_ e: AXUIElement, _ k: String) -> String { (a(e, k) as? String) ?? "" }
func kids(_ e: AXUIElement) -> [AXUIElement] { (a(e, "AXChildren") as? [AXUIElement]) ?? [] }
func all(_ e: AXUIElement, _ d: Int = 0) -> [AXUIElement] { d > 25 ? [] : [e] + kids(e).flatMap { all($0, d + 1) } }
let args = CommandLine.arguments
let pid = pid_t(args[1])!
let app = AXUIElementCreateApplication(pid)
func win() -> AXUIElement { ((a(app, "AXWindows") as? [AXUIElement]) ?? []).first! }
func els() -> [AXUIElement] { all(win()) }
func texts() -> [String] { els().filter { s($0, "AXRole") == "AXStaticText" }.map { s($0, "AXValue") } }
func press(_ e: AXUIElement) -> Int32 { AXUIElementPerformAction(e, "AXPress" as CFString).rawValue }
let t0 = Date()
func L(_ x: String) { print(String(format: "%.3f ", Date().timeIntervalSince(t0)) + x) }
func dump() {
    func walk(_ e: AXUIElement, _ d: Int) {
        if d > 25 { return }
        let v = s(e, "AXValue").replacingOccurrences(of: "\n", with: "⏎")
        print(String(repeating: "  ", count: d) + "\(s(e, "AXRole")) title=\(s(e, "AXTitle")) desc=\(s(e, "AXDescription")) val=\(v.prefix(110)) en=\(a(e, "AXEnabled").map { "\($0)" } ?? "")")
        kids(e).forEach { walk($0, d + 1) }
    }
    walk(win(), 0)
}
func waitIdle(_ timeout: Double = 30) -> Double {
    let s0 = Date()
    while Date().timeIntervalSince(s0) < timeout {
        let t = texts().joined(separator: "|")
        if !t.contains("Updating the prompt") && !t.contains("Reading delivery") && !t.contains("Preparing") { return Date().timeIntervalSince(s0) }
        usleep(40_000)
    }
    return -1
}
func menuButtons() -> [AXUIElement] { els().filter { ["AXMenuButton", "AXPopUpButton"].contains(s($0, "AXRole")) } }
// choose MENU_DESC_PREFIX ITEM_TITLE : open the menu whose description starts with prefix, press item
func choose(_ prefix: String, _ item: String) {
    guard let m = menuButtons().first(where: { s($0, "AXDescription").hasPrefix(prefix) || s($0, "AXTitle").hasPrefix(prefix) }) else { L("NO MENU \(prefix); have: \(menuButtons().map { s($0, "AXDescription") })"); return }
    L("menu '\(s(m, "AXDescription"))' before")
    _ = press(m); usleep(350_000)
    let items = all(m).filter { s($0, "AXRole") == "AXMenuItem" }
    L("  items: \(items.map { s($0, "AXTitle") })")
    guard let it = items.first(where: { s($0, "AXTitle") == item }) else { L("NO ITEM \(item)"); _ = AXUIElementPerformAction(m, "AXCancel" as CFString); return }
    let r = press(it); L("  pressed '\(item)' rc=\(r)")
    usleep(150_000); L("  idle after \(String(format: "%.2f", waitIdle()))s; status=\(texts().filter { $0.contains("Saved") || $0.contains("removed") || $0.contains("could not") || $0.contains("label") }.prefix(2))")
    L("  menus now: \(menuButtons().map { s($0, "AXDescription") })")
}
func copy(_ out: String) {
    let pb = NSPasteboard.general
    let saved: [[NSPasteboard.PasteboardType: Data]] = (pb.pasteboardItems ?? []).map { it in var d = [NSPasteboard.PasteboardType: Data](); for t in it.types { if let x = it.data(forType: t) { d[t] = x } }; return d }
    L("saved pasteboard: \(saved.count) items, \(saved.reduce(0) { $0 + $1.count }) typed payloads, changeCount=\(pb.changeCount)")
    guard let b = els().first(where: { s($0, "AXDescription") == "Copy prompt" }) else { L("no copy button"); return }
    L("copy enabled=\(a(b, "AXEnabled").map { "\($0)" } ?? "?")")
    _ = press(b); usleep(400_000)
    let after = pb.changeCount; let str = pb.string(forType: .string) ?? ""
    try? str.write(toFile: out, atomically: true, encoding: .utf8)
    L("copied chars=\(str.count) changeCount=\(after) status=\(texts().filter { $0.contains("copied") }.prefix(1))")
    if pb.changeCount == after {
        pb.clearContents()
        pb.writeObjects(saved.map { d -> NSPasteboardItem in let it = NSPasteboardItem(); for (t, x) in d { it.setData(x, forType: t) }; return it })
        let now: [[NSPasteboard.PasteboardType: Data]] = (pb.pasteboardItems ?? []).map { it in var d = [NSPasteboard.PasteboardType: Data](); for t in it.types { if let x = it.data(forType: t) { d[t] = x } }; return d }
        L("restored pasteboard identical=\(now == saved)")
    } else { L("pasteboard changed by someone else; not restoring") }
}
switch args[2] {
case "dump": dump()
case "choose": choose(args[3], args[4])
case "copy": copy(args[3])
case "pick":
    let p = menuButtons().first { s($0, "AXDescription") == "Recording" }!
    _ = press(p); usleep(300_000)
    let items = all(p).filter { s($0, "AXRole") == "AXMenuItem" }
    L("recording items=\(items.count)")
    _ = press(items[Int(args[3])!]); usleep(150_000); L("idle \(waitIdle())s; popup=\(s(p, "AXValue").prefix(60))")
case "review":
    let b = els().first { s($0, "AXDescription") == "Open waveform" }!
    let front = NSWorkspace.shared.frontmostApplication?.localizedName ?? ""
    L("press rc=\(press(b))"); usleep(150_000); L("idle \(waitIdle(180))s front before=\(front) after=\(NSWorkspace.shared.frontmostApplication?.localizedName ?? "") status=\(texts().filter { $0.contains("review") || $0.contains("waveform") }.prefix(1))")
default: print("modes: dump|choose P I|copy F|pick N|review")
}
