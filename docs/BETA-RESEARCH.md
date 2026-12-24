# English live speech on Apple silicon

## Design decision

The most promising experiment is **a stateful streaming recognizer for reading, plus one independent review of each finished phrase**. In Sunno Beta the most informative initial comparison is Parakeet Live against Parakeet Live + TDT and Parakeet Live + Whisper. The first reveals the quality of the drafts. The second tests whether a faster reviewer can finish before another phrase arrives. The third keeps the large-v3 reference for review. On macOS 26 also compare Apple Speech with Apple Speech · Fast and Apple Fast + Whisper.

A fast first word can coexist with an unreadable stream of revisions. The [test plan](SUNNO-BETA.md) evaluates time to stable words, final quality, retractions, silence and missed reviews together. Treat any uncorrected critical name, amount or negation as a reason to inspect the clip, including cases in which average accuracy improves.

## Where real-time latency comes from

A word waits for an audio frame, speech detection, a draft deadline, queued work, acoustic encoding, token prediction and display. A final also waits for endpoint silence. The relative cost changes as a person speaks. Sunno's snapshot path uses 32 ms frames, a 700 ms minimum draft buffer, a 450 ms draft interval before adaptation, a 520 ms silence setting and a 20 s maximum phrase. Pre-roll counts toward the buffer. These settings do not imply a fixed 700 ms wait from the start of speech. See [settings](../server/config.py) and the [actual worker](../server/pipeline.py).

Whisper's fixed acoustic window and autoregressive decoder make repeated snapshots expensive. Each new word can cause many earlier words to be generated again. Warm weights remove load time but cannot remove that repeated prediction. Measuring tokens per second alone also misses whether a scheduler drops stale drafts or a queued final blocks a new speaker. Inspect the actual input length per inference, encoder, prediction, timestamp alignment, total decode and queue measurements in the JSON. The [Whisper reference](https://github.com/openai/whisper) and [WhisperKit implementation](https://github.com/argmaxinc/argmax-oss-swift/blob/1e2a163736dfa5a198e637ae44c114e1c6d5cc2d/Sources/WhisperKit/Core/Models.swift) explain the model and available timings.

## Routes implemented in this release

### 1. Keep the same Whisper model and change scheduling

The rolling variant borrows the agreement idea from [Whisper-Streaming](https://arxiv.org/abs/2307.14743). It has a deliberately conservative word boundary check and never uses a stitched draft as a final. On an uncertain join the complete phrase is decoded again. Test repeated clauses, fast corrections and proper names near the boundary. A faster display paired with more rewrites is a failed experiment. [SimulStreaming](https://github.com/ufal/SimulStreaming) uses model alignment to decide when enough audio has arrived. An attention-based implementation would require decoder internals that Sunno's current service does not expose.

[Whisper Turbo](https://huggingface.co/openai/whisper-large-v3-turbo) reduces decoder depth from 32 layers to four. Beta uses the [WhisperKit September 2024 conversion](https://huggingface.co/argmaxinc/whisperkit-coreml/tree/main/openai_whisper-large-v3-v20240930). If the encoder accounts for most of a short draft, Turbo may help long statements more than the first word. Compare both.

### 2. Test where Core ML runs each stage

The reference retains WhisperKit defaults. Split lets Core ML use CPU or Neural Engine for the encoder and CPU or GPU for the decoder. GPU allows CPU and GPU for both. The same large-v3 weights and audio isolate placement. [Apple compute units](https://developer.apple.com/documentation/coreml/mlcomputeunits) are allowed devices. Core ML may choose CPU for some operations. Compare queue and prediction time on the M1 Max, then repeat on the M4 Pro and Max. An improvement only in GPU mode is evidence to investigate a GPU-native path. A wider GPU does little for a pipeline waiting for context or using the Neural Engine.

### 3. Use Apple's live recognition

[SpeechAnalyzer](https://developer.apple.com/videos/play/wwdc2025/277/) and [SpeechTranscriber](https://developer.apple.com/documentation/speech/speechtranscriber/preset) provide on-device transcription with revisable words. Sunno already requests user-initiated processing, retains models for the process lifetime and prepares a compatible audio format. The added progressive preset requests [fast results](https://developer.apple.com/documentation/speech/speechtranscriber/reportingoption/fastresults). Apple documents a smaller context window and an accuracy tradeoff. The pair of comparable Apple-only modes measures that cost. Asset setup uses the [system inventory](https://developer.apple.com/documentation/speech/assetinventory). The hybrid mode reviews audio independently with Whisper.

Apple's [time-indexed preset](https://developer.apple.com/documentation/speech/speechtranscriber/preset/timeindexedprogressivetranscription) could help localize revisions to uncertain spans. A future test should keep SpeechAnalyzer alive across endpoints rather than starting an analysis sequence per phrase, while carrying segment time ranges and separating revisions around a pause. That requires explicit handling of late results from the previous input. Start with a timeline of rapid turns and a device reset.

### 4. Give the live path its own streaming state

[Zipformer](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html) is a small CPU comparison. [Parakeet EOU](https://github.com/FluidInference/FluidAudio/blob/v0.18.8/Documentation/ASR/GettingStarted.md) and [Nemotron](https://huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b) run via a pinned, separate FluidAudio service. It preserves cache state between pushes and resets on each phrase. The service reads the accumulated partial transcript explicitly. A push can complete without returning text. [FluidAudio's Nemotron tiers](https://github.com/FluidInference/FluidAudio/blob/v0.18.8/Documentation/ASR/Nemotron.md) include a much longer throughput-oriented default. Beta chooses 560 ms. Parakeet uses 160 ms. Chunk sizes describe audio consumed at each step. They do not predict first-word latency.

[English Parakeet TDT v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) is a different reviewer from Whisper. It can skip acoustic frames through learned durations. Compare review completion and errors on repeated words. A real check on one conversational excerpt in [the runner log](https://github.com/desigrit/sunno-macos/actions/runs/51557482070) showed both fast engines substituting “some” for “sun” in a weather discussion. TDT recovered “sun”. That is a concrete example worth testing across accents. It cannot choose a winner on its own.

## What to investigate after the first hardware results

| Candidate | Reason to test | Evidence needed before integration |
|---|---|---|
| [Apple Core AI](https://developer.apple.com/videos/play/wwdc2026/324/) | Ahead-of-time specialization, profiling and custom kernels give more visibility into model bottlenecks. | Re-export one cached streaming encoder and compare identical states and logits with Core ML. Check deployment targets against the M1 before making a new runtime mandatory. |
| [Metal TensorOps and MPP](https://developer.apple.com/videos/play/wwdc2026/330/) and [MLX on M5](https://machinelearning.apple.com/research/exploring-llms-mlx-m5) | M5 introduces neural accelerators within the GPU, distinct from the Neural Engine. Dense encoding may benefit more than serial text prediction. | Trace matrix utilization, memory traffic and per-token synchronization. Repeat the same GPU path on M4. M5-specific hardware gains should never be applied to an M4 estimate. |
| [MLX Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) and [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | Alternative Metal paths, quantized models, and a Core ML encoder option in whisper.cpp can alter the placement bottleneck. | Only prioritize a second Whisper runtime if the GPU or Split rows improve prediction or the control is encoder-bound. Match weights, decoding and timestamps, including silence. Test app signing and offline loading. |
| [Stateful Core ML](https://developer.apple.com/documentation/coreml/mlstate) | Keeping state on device can reduce intermediate buffer copies and dispatch overhead. | Profile a model designed to reuse encoder state. Whisper's bidirectional features change when future audio arrives. Reusing a stale cache across appended audio can change words. |
| [Unified Nemotron](https://huggingface.co/nvidia/nemotron-labs-unified-asr-0.6b) | Multiple streaming latencies and offline recognition in one architecture could reduce duplicate memory. | Compare supported English tiers at matched word lag. Verify that switching modes preserves context and memory savings in the specific Core ML conversion. |
| [Phonon-2](https://github.com/FluidInference/FluidAudio/blob/v0.18.8/Documentation/ASR/Phonon2.md) and [Parakeet Ultra](https://github.com/FluidInference/FluidAudio/blob/v0.18.8/Documentation/ASR/ParakeetUltra.md) | Compact or updated Parakeet encoders are candidates for faster or more accurate reviews. | Keep the Live drafts fixed and substitute the reviewer. Test five-second, ten-second and long inputs, support on the installed OS, memory and English names. |
| [Moonshine Streaming](https://github.com/moonshine-ai/moonshine/blob/main/docs/models/available-models.md) and [Distil-Whisper](https://huggingface.co/distil-whisper/distil-large-v3.5) | Lightweight English options could improve the quality of CPU drafts or reduce review time. | Validate the actual incremental API, model-specific license and Mac packaging. A short-clip throughput test cannot establish behavior in a continuous conversation. |
| [Voxtral Realtime](https://huggingface.co/mistralai/Voxtral-Mini-4B-Realtime-2602) and [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) | Causal recognition with configurable delay, or a language-model-based recognizer, might improve context and difficult speech. | Establish a signed offline Mac runtime and compare memory, delayed or invented words and real streaming support. Qwen's published vLLM example does not establish equivalent Apple silicon behavior. |

### What I would optimize first

If early words are slow across all engines, measure conditioning, slice size and voice detection before replacing a model. If early words are quick but corrections lag, first compare the two reviewers and inspect expired jobs. If the live text is correct yet jumps around, test a short stable prefix with an explicitly provisional tail. If only the GPU variants improve on the Max, prioritize a Metal runtime. If none of the alternatives preserves conversation accuracy, retain the full reference and work on segmentation and draft cadence first.


## Brief replies and the first draft

The [timed Mac replay](https://github.com/desigrit/sunno-macos/actions/runs/51566320192) separated “you know” at the end of a public interview into its own 960 ms window. The streaming model kept both words. The Whisper review recorded zero encoder and prediction time. WhisperKit [defaults to a one-second tail guard](https://github.com/argmaxinc/argmax-oss-swift/blob/1e2a163736dfa5a198e637ae44c114e1c6d5cc2d/Sources/WhisperKit/Core/Configurations.swift#L208) and [checks it before entering the first window](https://github.com/argmaxinc/argmax-oss-swift/blob/1e2a163736dfa5a198e637ae44c114e1c6d5cc2d/Sources/WhisperKit/Core/TranscribeTask.swift#L113-L117). This also affects a first draft with 700 ms of audio.

All Beta Whisper paths allow the first decode of a short window, keep the normal speech and confidence checks, and preserve the original tail guard on longer clips. The control uses Sunno’s usual cadence with this same short-window fix. Check brief replies and false words on silence together. A fast empty response can hide missing speech.

On the [follow-up replay](https://github.com/desigrit/sunno-macos/actions/runs/51574307120), large-v3 ran its encoder and decoder on the 960 ms reply but produced no words. Turbo kept both words. In the hybrid, Zipformer supplied both words and a blank review left them intact. The report still flags that blank review. The functional check verifies the actual decode, the retained words and the accuracy gain on the longer phrase separately.
