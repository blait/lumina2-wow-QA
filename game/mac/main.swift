// EMBERFALL as a stand-alone Mac app: a native window around the bundled game. No network, no server.
import Cocoa
import WebKit
final class Files: NSObject, WKURLSchemeHandler {
    let root = Bundle.main.resourceURL!.appendingPathComponent("game").standardizedFileURL
    let types = ["html": "text/html", "js": "text/javascript", "css": "text/css", "jpg": "image/jpeg", "glb": "model/gltf-binary"]
    func webView(_ w: WKWebView, start t: WKURLSchemeTask) {
        let f = root.appendingPathComponent(t.request.url!.path).standardizedFileURL
        guard f.path.hasPrefix(root.path + "/"), let d = try? Data(contentsOf: f) else { t.didFailWithError(URLError(.fileDoesNotExist)); return }
        t.didReceive(HTTPURLResponse(url: t.request.url!, statusCode: 200, httpVersion: nil, headerFields: ["Content-Type": types[f.pathExtension] ?? "application/octet-stream", "Content-Length": "\(d.count)"])!)
        t.didReceive(d); t.didFinish()
    }
    func webView(_ w: WKWebView, stop t: WKURLSchemeTask) {}
}
final class GameView: WKWebView { override func acceptsFirstMouse(for e: NSEvent?) -> Bool { true } }
final class App: NSObject, NSApplicationDelegate {
    var win: NSWindow!
    func applicationDidFinishLaunching(_ n: Notification) {
        let c = WKWebViewConfiguration(); c.setURLSchemeHandler(Files(), forURLScheme: "game")
        c.preferences.inactiveSchedulingPolicy = .none  // keep running while another window is in front
        let v = GameView(frame: NSRect(x: 0, y: 0, width: 1280, height: 720), configuration: c)
        let q = NSSelectorFromString("_setWindowOcclusionDetectionEnabled:")  // private WebKit switch: keep drawing while fully covered
        if v.responds(to: q) { unsafeBitCast(v.method(for: q), to: (@convention(c) (AnyObject, Selector, Bool) -> Void).self)(v, q, false) }
        win = NSWindow(contentRect: v.frame, styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        win.title = "EMBERFALL"; win.contentView = v; win.center(); win.acceptsMouseMovedEvents = true; win.makeKeyAndOrderFront(nil); win.makeFirstResponder(v)
        let d = UserDefaults.standard; var u = URLComponents(string: "game://app/index.html")!
        u.queryItems = ["build", "preset", "view"].compactMap { k in d.string(forKey: k).map { URLQueryItem(name: k, value: $0) } }
        v.load(URLRequest(url: u.url!)); NSApp.activate(ignoringOtherApps: true)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ a: NSApplication) -> Bool { true }
}
let app = NSApplication.shared, del = App(); app.delegate = del; app.setActivationPolicy(.regular)
let m = NSMenu(), i = NSMenuItem(), s = NSMenu(); s.addItem(withTitle: "EMBERFALL 종료", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"); i.submenu = s; m.addItem(i); app.mainMenu = m
app.run()
