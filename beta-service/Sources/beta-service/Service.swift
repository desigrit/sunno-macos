import Foundation
import AVFoundation
import CoreML
import FluidAudio

// Use the same framed transport as WhisperKit. One service owns one model.
// Reserve the original stdout exclusively for frames, even during model downloads.
private struct Request: Decodable {
    var op: String
    var model: String?
    var path: String?
    var samples: Int?
    var final: Bool?
}

private enum Failure: Error { case truncated, invalidRequest, invalidAudio }

private func read(_ count: Int) throws -> Data {
    var data = Data()
    while data.count < count {
        let next = FileHandle.standardInput.readData(ofLength: count - data.count)
        if next.isEmpty { throw Failure.truncated }
        data.append(next)
    }
    return data
}

@main struct Service {
    static func main() async throws {
        let reply = FileHandle(fileDescriptor: dup(STDOUT_FILENO), closeOnDealloc: true)
        dup2(STDERR_FILENO, STDOUT_FILENO)
        var eou: StreamingEouAsrManager?
        var nemo: StreamingNemotronAsrManager?
        var tdt: AsrManager?
        let format = AVAudioFormat(standardFormatWithSampleRate: 16000, channels: 1)!
        while let header = try? read(4) {
            let size = Int(header.withUnsafeBytes { $0.loadUnaligned(as: UInt32.self) })
            guard size > 0, size < 65536 else { return }
            let request = try JSONDecoder().decode(Request.self, from: read(size))
            let count = request.samples ?? 0
            guard (0...480000).contains(count) else { return }
            let raw = try read(count * 4)
            var response: [String: Any] = ["ok": true]
            do {
                switch request.op {
                case "probe":
                    response["version"] = "0.18.8"
                case "load":
                    guard let path = request.path else { throw Failure.invalidRequest }
                    let root = URL(fileURLWithPath: path, isDirectory: true)
                    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
                    switch request.model {
                    case "eou":
                        let config = MLModelConfiguration()
                        config.computeUnits = .cpuAndNeuralEngine
                        let service = StreamingEouAsrManager(configuration: config, chunkSize: .ms160)
                        try await service.loadModels(to: root)
                        eou = service
                    case "nemotron":
                        let service = StreamingNemotronAsrManager(requestedChunkSize: .ms560)
                        try await service.loadModels(to: root)
                        nemo = service
                    case "tdt":
                        let models = try await AsrModels.downloadAndLoad(
                            to: root.appendingPathComponent("english-tdt"), version: .v2)
                        tdt = AsrManager(models: models)
                    default: throw Failure.invalidRequest
                    }
                case "reset":
                    await eou?.reset()
                    await nemo?.reset()
                case "transcribe":
                    if let tdt {
                        let samples = raw.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) }
                        let layers = await tdt.decoderLayerCount
                        var state = try TdtDecoderState(decoderLayers: layers)
                        let result = try await tdt.transcribe(samples, decoderState: &state)
                        response["text"] = result.text
                        break
                    }
                    guard let buffer = AVAudioPCMBuffer(pcmFormat: format,
                                                      frameCapacity: AVAudioFrameCount(max(1, count)))
                    else { throw Failure.invalidAudio }
                    buffer.frameLength = AVAudioFrameCount(count)
                    if count > 0 {
                        raw.copyBytes(to: UnsafeMutableRawBufferPointer(
                            start: buffer.floatChannelData![0], count: raw.count))
                    }
                    let final = request.final == true
                    if let eou {
                        if count > 0 { _ = try await eou.process(audioBuffer: buffer) }
                        response["text"] = final ? try await eou.finish() : await eou.getPartialTranscript()
                    } else if let nemo {
                        if count > 0 { _ = try await nemo.process(audioBuffer: buffer) }
                        response["text"] = final ? try await nemo.finish() : await nemo.getPartialTranscript()
                    } else { throw Failure.invalidRequest }
                default: throw Failure.invalidRequest
                }
            } catch {
                response = ["ok": false, "error": "\(error.localizedDescription) (\(error))"]
            }
            let body = try JSONSerialization.data(withJSONObject: response)
            var length = UInt32(body.count).littleEndian
            try reply.write(contentsOf: Data(bytes: &length, count: 4))
            try reply.write(contentsOf: body)
        }
    }
}

