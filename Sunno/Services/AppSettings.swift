import Foundation
import SwiftUI
import AppKit

/// Preferences, and the two window geometries.
///
/// Stored in UserDefaults rather than a JSON file beside the model cache. The Windows build
/// hand-rolls a settings file because WinUI has no equivalent; macOS does, it is backed up
/// and migrated by the system, and a hand-rolled file would be a worse version of it.
///
/// Compact and expanded geometry are remembered separately, and that is a real requirement
/// rather than a nicety: the two modes are used in different places on the screen and at very
/// different sizes, and collapsing them to one frame means every switch moves the window to
/// somewhere the user did not leave it.
@MainActor
final class AppSettings: ObservableObject {

    private let defaults: UserDefaults

    @Published var showClarity: Bool {
        didSet { defaults.set(showClarity, forKey: Keys.showClarity) }
    }

    @Published var forceCPU: Bool {
        didSet { defaults.set(forceCPU, forKey: Keys.forceCPU) }
    }

    @Published var captionFontSize: CGFloat {
        didSet { defaults.set(Double(captionFontSize), forKey: Keys.captionFontSize) }
    }

    @Published var alwaysOnTop: Bool {
        didSet { defaults.set(alwaysOnTop, forKey: Keys.alwaysOnTop) }
    }

    @Published var isCompact: Bool {
        didSet { defaults.set(isCompact, forKey: Keys.isCompact) }
    }

    @Published var spokenLanguage: String {
        didSet { defaults.set(spokenLanguage, forKey: Keys.spokenLanguage) }
    }
    @Published var translateTo: String {
        didSet { defaults.set(translateTo, forKey: Keys.translateTo) }
    }
    @Published var isSidebarCollapsed: Bool {
        didSet { defaults.set(isSidebarCollapsed, forKey: Keys.isSidebarCollapsed) }
    }

    @Published var selectedModel: String? {
        didSet { defaults.set(selectedModel, forKey: Keys.selectedModel) }
    }

    /// The capture device, remembered across launches.
    ///
    /// The index alone is not enough and the Windows build learned this the hard way
    /// (`MainWindow.xaml.cs:2491-2619`): indices are positional, so plugging in an interface
    /// renumbers everything after it and the saved index silently selects a different device.
    /// A Core Audio UID is authoritative. Old names migrate only when unambiguous.
    @Published var deviceIndex: Int? {
        didSet { defaults.set(deviceIndex ?? -1, forKey: Keys.deviceIndex) }
    }

    /// Held to re-find the device, and never written to a log or the diagnostics export:
    /// "Headset (R-Phonak hearing aid)" is health information arriving through a field nobody
    /// thinks of as sensitive.
    @Published var deviceName: String? {
        didSet { defaults.set(deviceName, forKey: Keys.deviceName) }
    }

    @Published var deviceKind: String {
        didSet { defaults.set(deviceKind, forKey: Keys.deviceKind) }
    }

    @Published var deviceEndpointID: String? {
        didSet { defaults.set(deviceEndpointID, forKey: Keys.deviceEndpointID) }
    }

    @Published var deviceFollowsDefault: Bool {
        didSet { defaults.set(deviceFollowsDefault, forKey: Keys.deviceFollowsDefault) }
    }

    var inputTarget: AudioInputTarget {
        if deviceKind == "combined" {
            return AudioInputTarget(kind: "combined", followDefault: true)
        }
        return AudioInputTarget(kind: deviceKind,
                         endpointID: deviceEndpointID, name: deviceName,
                         index: deviceIndex, followDefault: deviceFollowsDefault)
    }

    func rememberInput(_ target: AudioInputTarget) {
        deviceKind = target.kind
        deviceEndpointID = target.endpointID
        deviceFollowsDefault = target.followDefault
        deviceName = target.name
        deviceIndex = target.followDefault ? nil : target.index
    }

    /// Whether the user has ever finished setup on this machine. Absent means a genuine first
    /// run, which is what lets the app open straight onto the model picker instead of showing
    /// a window it cannot use yet.
    @Published var hasCompletedSetup: Bool {
        didSet { defaults.set(hasCompletedSetup, forKey: Keys.hasCompletedSetup) }
    }

    /// Whether the app has already explained why system audio needs the screen recording
    /// permission. Shown once, because a warning repeated on every use stops being read.
    @Published var hasSeenScreenCaptureExplanation: Bool {
        didSet { defaults.set(hasSeenScreenCaptureExplanation,
                              forKey: Keys.hasSeenScreenCaptureExplanation) }
    }

    /// Where recordings are written. Nil means the engine's own default,
    /// `~/Sunno/Recordings`.
    ///
    /// Nil rather than a resolved path on purpose: writing the default in here would bake one
    /// machine's home directory into a preference, and a folder that is only created when a
    /// recording is actually saved must not be pre-empted by a default that looks chosen.
    @Published var recordingsPath: String? {
        didSet { defaults.set(recordingsPath, forKey: Keys.recordingsPath) }
    }

    /// Mirrors the system setting so views can branch without each one asking AppKit.
    /// Refreshed by `WindowChrome`, which is already observing the notification.
    @Published var reduceMotion: Bool = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion

    static let fontSizes: [CGFloat] = [15, 17, 20, 24, 28, 34, 40]

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        showClarity = defaults.object(forKey: Keys.showClarity) as? Bool ?? true
        forceCPU = defaults.bool(forKey: Keys.forceCPU)
        let size = defaults.double(forKey: Keys.captionFontSize)
        captionFontSize = size > 0 ? CGFloat(size) : 20
        // On by default, matching the Windows build. A captioning window that other windows
        // cover is a captioning window nobody can read: the whole point is to follow a
        // conversation while doing something else, and every alternative to this default
        // asks the user to discover a setting before the app does its job.
        alwaysOnTop = defaults.object(forKey: Keys.alwaysOnTop) as? Bool ?? true
        isCompact = defaults.bool(forKey: Keys.isCompact)
        spokenLanguage = defaults.string(forKey: Keys.spokenLanguage) ?? "en"
        translateTo = defaults.string(forKey: Keys.translateTo) ?? "off"
        isSidebarCollapsed = defaults.bool(forKey: Keys.isSidebarCollapsed)
        selectedModel = defaults.string(forKey: Keys.selectedModel)
        let savedIndex = defaults.object(forKey: Keys.deviceIndex) as? Int ?? -1
        deviceIndex = savedIndex >= 0 ? savedIndex : nil
        deviceName = defaults.string(forKey: Keys.deviceName)
        deviceKind = defaults.string(forKey: Keys.deviceKind)
            ?? (defaults.bool(forKey: Keys.deviceIsLoopback) ? "loopback" : "microphone")
        deviceEndpointID = defaults.string(forKey: Keys.deviceEndpointID)
        deviceFollowsDefault = defaults.object(forKey: Keys.deviceFollowsDefault) as? Bool
            ?? (defaults.string(forKey: Keys.deviceName) == "System audio (this Mac)"
                || defaults.bool(forKey: Keys.deviceIsLoopback)
                || (savedIndex < 0
                    && defaults.string(forKey: Keys.deviceName) == nil))
        hasCompletedSetup = defaults.bool(forKey: Keys.hasCompletedSetup)
        hasSeenScreenCaptureExplanation =
            defaults.bool(forKey: Keys.hasSeenScreenCaptureExplanation)
        recordingsPath = defaults.string(forKey: Keys.recordingsPath)
    }

    func stepFontSize(by delta: Int) {
        let sizes = Self.fontSizes
        let current = sizes.firstIndex(of: captionFontSize)
            ?? sizes.firstIndex(where: { $0 >= captionFontSize })
            ?? 2
        let next = min(max(current + delta, 0), sizes.count - 1)
        captionFontSize = sizes[next]
    }

    // MARK: - Window frames

    func frame(compact: Bool) -> NSRect? {
        let key = compact ? Keys.compactFrame : Keys.expandedFrame
        guard let raw = defaults.string(forKey: key), !raw.isEmpty else { return nil }
        let rect = NSRectFromString(raw)
        return rect.width > 0 && rect.height > 0 ? rect : nil
    }

    func setFrame(_ rect: NSRect, compact: Bool) {
        defaults.set(NSStringFromRect(rect), forKey: compact ? Keys.compactFrame : Keys.expandedFrame)
    }

    private enum Keys {
        static let showClarity = "showClarity"
        static let forceCPU = "forceCPU"
        static let captionFontSize = "captionFontSize"
        static let alwaysOnTop = "alwaysOnTop"
        static let isCompact = "compactMode"
        static let spokenLanguage = "spokenLanguage"
        static let translateTo = "translateTo"
        static let isSidebarCollapsed = "sidebarCollapsed"
        static let selectedModel = "selectedModel"
        static let deviceIndex = "deviceIndex"
        static let deviceName = "deviceName"
        static let deviceKind = "deviceKind"
        static let deviceIsLoopback = "deviceIsLoopback"
        static let deviceEndpointID = "deviceEndpointID"
        static let deviceFollowsDefault = "deviceFollowsDefault"
        static let hasCompletedSetup = "hasCompletedSetup"
        static let hasSeenScreenCaptureExplanation = "hasSeenScreenCaptureExplanation"
        static let recordingsPath = "recordingsPath"
        static let compactFrame = "compactFrame"
        static let expandedFrame = "expandedFrame"
    }
}
