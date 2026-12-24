import AppKit
import SwiftUI

@main struct BetaRender {
    @MainActor static func main() throws {
        _ = NSApplication.shared
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let app = folder.appendingPathComponent("Sunno Beta.app")
        let files = folder.appendingPathComponent("Test Files")
        try FileManager.default.createDirectory(at: files, withIntermediateDirectories: true)
        let interviews = files.appendingPathComponent("Sunno Interviews.zip")
        try Data().write(to: interviews)
        precondition(TestKit.find(beside: app) == nil)
        let config: [String: Any] = ["format": 1, "interviews_sha256": String(repeating: "a", count: 64)]
        try JSONSerialization.data(withJSONObject: config).write(to: files.appendingPathComponent("Sunno Test.json"))
        precondition(TestKit.find(beside: app)?.interviews == interviews)
        let session = Session()
        precondition(session.methods.count == 15 && session.issue.isEmpty)
        let out = URL(fileURLWithPath: "beta-checks")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        for dark in [false, true] {
            let size = dark ? CGSize(width: 760, height: 555) : CGSize(width: 940, height: 730)
            let window = NSWindow(contentRect: NSRect(origin: .zero, size: size), styleMask: [.borderless],
                                  backing: .buffered, defer: false)
            window.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
            let view = NSHostingView(rootView: BetaView(session: session, bench: dark)
                .frame(width: size.width, height: size.height).background(Color(nsColor: .windowBackgroundColor)))
            window.contentView = view
            window.orderFrontRegardless()
            RunLoop.main.run(until: Date(timeIntervalSinceNow: 0.45))
            view.layoutSubtreeIfNeeded()
            let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
            view.cacheDisplay(in: view.bounds, to: bitmap)
            let image = bitmap.representation(using: .png, properties: [:])!
            precondition(image.count > 5000)
            try image.write(to: out.appendingPathComponent(dark ? "compare.png" : "live.png"))
            window.orderOut(nil)
        }
    }
}
