import Foundation
import SwiftUI

/// One line in the transcript.
///
/// Speaker identity is held as an id rather than a resolved name, and the name is looked up
/// through the roster at render time. That is not a style preference: renaming, merging and
/// deleting a speaker all rewrite history, and a line that had baked in a copy of the name
/// would keep showing the old one. The Windows build learned this the hard way, and its
/// comment is worth repeating: in a transcript, for a deaf user, this is the only record of
/// who said what.
struct CaptionLine: Identifiable, Equatable {
    /// The engine's utterance number. Unique within one engine process and **not** beyond it:
    /// the pipeline counts from zero, so every restart hands out 1, 2, 3 again.
    let utteranceId: Int

    /// Which engine process produced this line.
    ///
    /// Without it the client keys on `utteranceId` alone, and a restart — switching to system
    /// audio, changing microphone, changing model — makes the new process's first utterance
    /// match the transcript's oldest line and overwrite it. What that looks like from the
    /// outside is new speech appearing at the *top* of the transcript and the conversation
    /// being eaten from the beginning.
    let generation: Int

    var id: String { "\(generation).\(utteranceId)" }

    var text: String
    var translation: String? = nil
    var displayedText: String { translation ?? text }
    var speakerId: Int?
    var isFinal: Bool
    var clarity: Int?
    var words: [WordScore]
    var startedAt: Date?

    /// Who said this, captured at the moment the engine that heard them was replaced.
    ///
    /// Speaker ids are not stable across engine processes — the roster is rebuilt from voice
    /// profiles and handed fresh, compact ids — so a line from an earlier session must stop
    /// resolving its speaker against the live roster. Without this, restarting for system
    /// audio re-credited everything already on screen to whoever happened to take the same id
    /// in the new process. In a transcript that is, for a deaf user, the only record of who
    /// said what.
    var frozenSpeaker: SpeakerRow?

    struct WordScore: Equatable {
        let text: String
        let probability: Double
        var isUncertain: Bool { probability < Theme.lowConfidenceBelow }
    }

    var timeLabel: String {
        guard let startedAt else { return "" }
        let formatter = DateFormatter()
        formatter.dateFormat = "HH:mm"
        return formatter.string(from: startedAt)
    }
}

/// A person the engine has heard.
struct SpeakerRow: Identifiable, Equatable {
    let id: Int
    var label: String
    var named: Bool
    var isSelf: Bool

    /// "You" wins over the given name on the line itself, matching the Windows build. The
    /// sidebar shows both, because there it is a roster rather than an attribution.
    var displayLabel: String { isSelf ? "You" : label }
    var sidebarLabel: String { isSelf ? "\(label) (You)" : label }
}

/// Everything on screen, assembled from the event stream.
///
/// The ordering rules here are the ones the backend guarantees and the ones a client is
/// obliged to honour. `speaker_merged` and `speaker_deleted` always arrive BEFORE the roster
/// that reflects them, precisely so this type can move already-displayed lines onto the
/// surviving id first. Handle them in the other order and those captions keep the name of
/// someone the user just asked the app to forget.
@MainActor
final class TranscriptStore: ObservableObject {

    @Published private(set) var lines: [CaptionLine] = []
    @Published private(set) var speakers: [SpeakerRow] = []
    @Published private(set) var catalog: [BackendEvent.CatalogEntry] = []

    @Published private(set) var state: String = "starting"
    @Published private(set) var isRunning: Bool = false
    @Published private(set) var wantedRunning: Bool = false
    private var inputOwnsProblem = false
    @Published private(set) var spokenChoices: [String] = []
    @Published private(set) var translationChoices: [String] = []
    @Published private(set) var spokenLanguage = "en"
    @Published private(set) var translationTarget = "off"
    @Published private(set) var detectedLanguage: String?
    @Published private(set) var preparingLocale: String?
    @Published private(set) var preparingTranslation = false
    @Published private(set) var activeModel: String?
    /// The audio device name, held for display only. Deliberately never written to a log or
    /// into the diagnostics export: "Headset (R-Phonak hearing aid)" is health information
    /// arriving through a field nobody thinks of as sensitive.
    @Published private(set) var deviceName: String?

    /// The two values that move at audio rate, in objects of their own so a level event ten
    /// times a second does not invalidate every view watching this store. See `AudioMeter`.
    let meter = AudioMeter()
    let clock = SessionClock()

    /// Bumped for every engine process, so utterance numbers from different ones cannot
    /// collide. See `CaptionLine.generation`.
    private var generation = 0

    /// A new engine is starting. Anything it says from here belongs to a new numbering.
    ///
    /// Everything already on screen has its speaker written into it first, because the roster
    /// about to arrive describes different people under the same ids.
    func beginEngineSession() {
        for index in lines.indices where lines[index].frozenSpeaker == nil {
            lines[index].frozenSpeaker = speaker(lines[index].speakerId)
        }
        spokenChoices = []
        translationChoices = []
        preparingLocale = nil
        detectedLanguage = nil
        generation += 1
    }

    @Published private(set) var problem: Problem?
    @Published private(set) var download: Download?
    @Published private(set) var needsModelChoice: Bool = false

    struct Problem: Equatable {
        let message: String
        /// `mic_denied`, `mic_unavailable`, `capture_failed`, or nil when the engine could
        /// not say. The UI offers a specific remedy only for the ones it recognises.
        let code: String?
        var severity: Severity = .warning

        /// How alarming this is, which the banner renders differently.
        ///
        /// Three levels rather than one, because once the app started reporting that a
        /// microphone had been swapped, every one of those arrived wearing the same orange
        /// triangle as a dead engine. "Your headset went away and I picked another one" is
        /// news, not a fault, and dressing it as a fault teaches people to ignore the banner
        /// that will one day be telling them nothing is being transcribed.
        enum Severity: Equatable {
            case info
            case warning
            case error
        }
    }

    struct Download: Equatable {
        let model: String
        var percent: Double
        var failed: String?
    }

    /// Surfaced by the app rather than the engine, for failures the engine never sees: it
    /// cannot report that system audio was refused, because on macOS it never touches it.
    func reportProblem(_ message: String, code: String?,
                       severity: Problem.Severity = .warning) {
        inputOwnsProblem = false
        problem = Problem(message: message, code: code, severity: severity)
    }

    /// Something worth saying that is not a fault: a microphone that changed, a folder that
    /// will be used next time.
    ///
    /// Sticky in the same way a problem is, and deliberately: a notice cleared by the next
    /// `listening` frame would vanish within a second of appearing, which is how the Windows
    /// build learned to make these survive status updates.
    func note(_ message: String) {
        inputOwnsProblem = false
        problem = Problem(message: message, code: nil, severity: .info)
    }

    /// Clear whatever the banner is showing. The user has dealt with it, or it stopped being
    /// true.
    func dismissProblem() {
        inputOwnsProblem = false
        problem = nil
    }

    func speaker(_ id: Int?) -> SpeakerRow? {
        guard let id else { return nil }
        return speakers.first { $0.id == id }
    }

    /// The speaker for a line, which is not the same question as the speaker for an id.
    ///
    /// A line from the engine session running now resolves against the live roster, so a
    /// rename or a merge relabels it. A line from an earlier one uses what was frozen into it,
    /// because its id no longer means the same person.
    func speaker(for line: CaptionLine) -> SpeakerRow? {
        if let frozen = line.frozenSpeaker { return frozen }
        return speaker(line.speakerId)
    }

    func clear() {
        lines.removeAll()
        // A new conversation, so the count starts over. The only thing that resets it.
        clock.reset()
    }

    // MARK: - Event intake

    func apply(_ event: BackendEvent) {
        switch event.kind {

        case .status:
            state = event.state ?? state
            if let running = event.running { isRunning = running }
            wantedRunning = event.wanted ?? event.running ?? wantedRunning
            if let model = event.model { activeModel = model }
            if let device = event.device { deviceName = device }
            // Captions starting clears a fault, because the fault is evidently over. A notice
            // is not a fault and must survive: "your microphone changed" arrives moments
            // before the engine reports listening on the replacement, so clearing on that
            // frame would delete the explanation a fraction of a second after showing it.
            if event.state == "listening", !inputOwnsProblem, problem?.severity != .info { problem = nil }

            // The clock follows capture, not the socket. Losing the connection does not stop
            // the microphone, and the count measures the conversation rather than any one
            // capture run.
            if event.state == "listening", isRunning {
                clock.start()
            } else if isRunning == false || event.state == "stopped" {
                clock.pause()
                meter.silence()
            }

        case .input:
            if let running = event.running { isRunning = running }
            if let wanted = event.wanted { wantedRunning = wanted }
            if event.state == "ready" || event.state == "selected" {
                if inputOwnsProblem { problem = nil; inputOwnsProblem = false }
            } else if let message = event.message {
                inputOwnsProblem = true
                // A rollback target names the healthy old source, not the denied candidate.
                // Do not offer that source's permission settings for a failed switch.
                let code: String? = event.state == "failed" && isRunning ? nil
                    : event.code == "capture_denied"
                        ? (event.target?.kind == "loopback" ? "screen_denied" : "mic_denied")
                        : event.code == "output_denied" ? "screen_denied" : event.code
                problem = Problem(message: message, code: code,
                    severity: event.state == "opening" || event.state == "recovering" || isRunning ? .info : .warning)
            }
            if !isRunning { clock.pause(); meter.silence() }

        case .partial, .final, .correction:
            upsert(event)

        case .discard:
            if let id = event.id {
                lines.removeAll {
                    $0.generation == generation && $0.utteranceId == id && !$0.isFinal
                }
            }

        case .spokenLanguage:
            spokenChoices = event.choices ?? []
            spokenLanguage = event.selected ?? "en"
            detectedLanguage = event.detected
            preparingLocale = event.preparing
            if let message = event.message { reportProblem(message, code: nil) }
        case .translationState:
            translationChoices = event.choices ?? []
            let selected = event.selected ?? "off"
            if selected != translationTarget {
                for index in lines.indices { lines[index].translation = nil }
            }
            translationTarget = selected
            preparingTranslation = event.phase == "preparing"
            if let message = event.message { reportProblem(message, code: nil) }
        case .translation:
            if event.targetLanguage == translationTarget, let at = event.startedAt,
               let index = lines.firstIndex(where: { line in
                   line.generation == generation && line.utteranceId == event.id && line.isFinal &&
                   line.text == event.original && abs((line.startedAt?.timeIntervalSince1970 ?? 0) - at) < 0.001
               }) { lines[index].translation = event.text }
        case .speechStart:
            break   // No visual today. Kept for latency work; see the contract test.

        case .level:
            meter.update(db: event.db, speaking: event.speaking ?? false)
            // Proof that capture is alive, which is the whole basis of the stall warning.
            clock.sawAudio()

        case .roster:
            speakers = (event.speakers ?? []).map {
                SpeakerRow(id: $0.id, label: $0.label, named: $0.named, isSelf: $0.isSelf)
            }

        case .speakerMerged:
            // Before the roster, on purpose. See the type comment.
            if let from = event.mergedFrom, let into = event.mergedInto {
                for index in lines.indices
                where lines[index].generation == generation
                    && lines[index].speakerId == from {
                    lines[index].speakerId = into
                }
            }

        case .speakerDeleted:
            if let id = event.id {
                for index in lines.indices
                where lines[index].generation == generation
                    && lines[index].speakerId == id {
                    lines[index].speakerId = nil
                }
            }

        case .modelRequired:
            catalog = event.catalog ?? []
            needsModelChoice = true

        case .modelCatalog:
            catalog = event.catalog ?? []
            activeModel = event.current ?? activeModel

        case .downloadStarted:
            download = Download(model: event.model ?? "", percent: 0, failed: nil)

        case .downloadProgress:
            if var current = download {
                current.percent = event.percent ?? current.percent
                download = current
            }

        case .downloadComplete:
            download = nil
            needsModelChoice = false

        case .downloadFailed:
            download = Download(model: event.model ?? "", percent: 0,
                                failed: event.message ?? "The download did not finish.")

        case .error:
            if let running = event.running { isRunning = running }
            // A capture problem is a warning: captions have stopped but the app has not.
            // Anything the engine could not name is an error, because an unrecognised
            // failure is the one most likely to mean nothing is working.
            let known = ["mic_denied", "mic_unavailable", "capture_failed", "screen_denied", "correction_failed", "correction_unavailable"]
            problem = Problem(message: event.message ?? "Something went wrong.",
                              code: event.code,
                              severity: known.contains(event.code ?? "") ? .warning : .error)

        case .recording:
            // Owned by RecordingController, which the app hands every event to. Named here
            // rather than swept into `unknown` so the compiler keeps making this decision
            // explicit if the protocol grows.
            break

        case .unknown:
            break
        }
    }

    /// Provisional text is replaced in place by the final for the same utterance, exactly
    /// once, which is the BBC and DCMP live-subtitle convention the Windows build follows:
    /// corrections land at the sentence boundary rather than churning word by word.
    private func upsert(_ event: BackendEvent) {
        guard let id = event.id else { return }

        let words = (event.words ?? []).map {
            CaptionLine.WordScore(text: $0.t, probability: $0.p)
        }
        let startedAt = event.startedAt.map { Date(timeIntervalSince1970: $0) }

        if let index = lines.firstIndex(where: {
            $0.generation == generation && $0.utteranceId == id
        }) {
            // An in-flight provisional must never undo a final or corrected sentence.
            if event.kind == .partial && lines[index].isFinal { return }
            if event.kind == .correction, let time = event.startedAt,
               let original = lines[index].startedAt,
               abs(original.timeIntervalSince1970 - time) > 0.001 { return }
            if event.text != lines[index].text { lines[index].translation = nil }
            lines[index].text = event.text ?? lines[index].text
            lines[index].isFinal = (event.kind != .partial)
            lines[index].clarity = event.clarity
            lines[index].words = words
            if event.kind != .correction, let speakerId = event.speakerId { lines[index].speakerId = speakerId }
        } else {
            // A late correction cannot resurrect cleared history or cross engine sessions.
            if event.kind == .correction { return }
            lines.append(CaptionLine(
                utteranceId: id,
                generation: generation,
                text: event.text ?? "",
                speakerId: event.speakerId,
                isFinal: event.kind == .final,
                clarity: event.clarity,
                words: words,
                startedAt: startedAt
            ))
        }
    }
}
