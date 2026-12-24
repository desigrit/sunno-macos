# Sunno Beta for Apple silicon

Use this build to answer two questions. How far behind the speaker are the words I can trust? When the words settle, did the faster method miss anything that Whisper large-v3 got right?

## Portable interview test

If you received a private test folder, transfer the ZIP intact. Expand it on the Mac and open **Sunno Beta** beside **Test Files**. Keep the Mac plugged in with its lid open. Sunno verifies the bundled models and runs all available methods on the same interview clips at normal speed. The comparison uses the audio files directly. It does not need microphone or screen recording access. macOS 26 or later manages the English Apple Speech asset and may need a connection to download it.

The report opens automatically. It includes differences from the PC timings when the interview ZIP matches the full PC run. The text references are machine drafts until reviewed. Use the playback files in the interview ZIP to check disputed words. The app keeps a completed comparison on that Mac. Opening the folder again lets you inspect it or run another test. If the app has been separated from its folder, use **Compare > Use interviews** and select **Test Files/Sunno Interviews.zip**, then **Full** and **Run comparison**.

Only the app and public clips ship in the public prerelease. Keep your private test folder and reports on your own devices.

## First run with the standalone app

Install the [beta ZIP](https://github.com/desigrit/sunno-macos/releases/tag/v1.0.100.0-beta.1) beside Sunno. The beta requires an Apple silicon Mac with macOS 14 or newer. Use macOS 26 or newer for the Apple Speech rows. Keep 12 GB free for the whole selection, allow internet access on first use and leave the lid open. Close regular Sunno before comparing speeds. Model weights download on demand, and are cached separately from regular Sunno. The app identifier is `com.desigrit.sunno.beta`. No stable update feed is attached.

1. Choose **Compare > All available methods > Quick** and click **Run comparison**. Included names have check marks. An unavailable Apple speech asset or a model download failure is listed separately. Cancel preserves the completed trials.
2. Open the report. Use the **Inspect the words** section to read difficult cases side by side with the human reference, then expand their caption timeline. Look for wrong names, negation, numbers, vanishing words, false starts and corrections that arrive a sentence late.
3. Select **Selected + Whisper large-v3**, pick a promising method and run **Full** with **Repeat in reverse order**. The same code and settings run in Live captions. Stop before changing methods or switching between testing and listening. Pause keeps the engines loaded.
4. **Show in Finder** opens the report folder. Save both `Report.html` and `results.json` for comparison. No audio is captured during a benchmark. The report includes references and transcripts of test files, even when you provide personal examples.
5. For daily use, test the finalists on your actual videos with **Live captions > System audio**. The microphone and combined mode follow the current system defaults. Screen and system audio recording permission is required for playback capture. Use headphones for combined audio.

The working directory is `~/Library/Application Support/Sunno Beta`. Reports are in `Reports`. Live captions remain in the window until you clear or close it. No recordings, speaker identification, translation or live transcripts are saved by the beta.

## Compare private interviews

In **Compare**, click **Use interviews**. Choose the private Sunno interview ZIP or its extracted folder. This replaces the public speech clips. The app remembers your selection on this Mac. Use **Use built-in** to switch back. The interview pack is separate from GitHub releases and CI.

- **Quick** plays six interview excerpts plus the silence and noise checks.
- **Full** plays all 18 excerpts plus the quiet checks. Results separate the microphone, remote speech and exchanges between speakers.
- **Endurance** adds three sustained blocks with short gaps to test backlog and corrections.

Local draft references show how much transcripts differ. The report withholds its accuracy recommendation when a machine wrote those references. For a reviewed run, extract the pack, check each text file against the matching WAV, edit the text where needed, then set the top-level `"reviewed"` field in `interviews.json` to `true` and choose that folder. A changed transcript invalidates the corresponding timing estimates. Reports contain the sample text. Keep those reports private.

For a terminal run, add `--interviews "/path/to/Sunno Interviews.zip"`. This option works without copying your recordings into the app.

## What changes between the 15 methods

| Method | Live work | Completed phrase | Question |
|---|---|---|---|
| Whisper large-v3 | Growing audio, default Core ML placement | Full large-v3 with word timing | How does the current caption strategy perform? |
| Whisper · Split | Same audio, CPU or Neural Engine encoder and CPU or GPU decoder | Same split | Is text prediction holding the Neural Engine path back? |
| Whisper · GPU | CPU or GPU for encoder and decoder | Same placement | Does a larger GPU improve this workload? |
| Whisper · Rolling | Previous agreement plus a five-second tail after six seconds | Full original audio | Can we safely avoid decoding earlier words? |
| Whisper Turbo | Smaller decoder, same scheduling | Turbo | What does decoder depth cost? |
| Zipformer | CPU streaming transducer | Flush its state | What is possible on a small model? |
| Zipformer + Whisper | Same CPU drafts | Large-v3 in parallel | Can a separate processor keep the drafts responsive? |
| Parakeet Live | English streaming, 160 ms input chunks | Flush the stream | Does a small native transducer keep up? |
| Parakeet Live + TDT | Same Parakeet drafts | English Parakeet TDT v2 | Can a fast, non-Whisper reviewer keep up better? |
| Parakeet Live + Whisper | Same Parakeet drafts | Large-v3 in parallel | Can we keep large-v3 accuracy and reduce reading lag? |
| Nemotron Live | Cached English streaming, 560 ms chunks | Flush the stream | Does added context reduce mistakes enough to justify the wait? |
| Nemotron + Whisper | Same Nemotron drafts | Large-v3 in parallel | Are stronger drafts worth the cost with a reviewer? |
| Apple Speech | System model, volatile results | System final | How fast is the existing Apple path? |
| Apple Speech · Fast | Apple's progressive preset | System final | What does requesting faster partials change? |
| Apple Fast + Whisper | Same early Apple results | Large-v3 in parallel | How do Apple's native drafts and Whisper corrections work together? |

**How the alternatives work.** Streaming recognizers only receive samples that arrived since their last successful call. Coalescing draft requests preserves the audio between calls. Reviewers start and warm before listening. A separate bounded queue sends one complete phrase to the reviewer, even when the streaming recognizer emitted an empty final. Live text stays readable if a review fails. A queue that has two pending reviews discards the oldest on overflow. A review older than 12 seconds expires. Both events count against the method.

Rolling Whisper requires a unique three-word overlap near the start of its new window and agreement in two previous drafts at that boundary. A failed match pays for a second, full decode and is counted. The final always gets the entire phrase. A low reuse count or a high fallback count is a reason to reject this strategy even if a single clip looked fast.

## Automatic test plan

Replay runs at wall-clock speed through Sunno's 16 kHz, 32 ms frame path, Silero voice detection, audio conditioning, endpointing, coalescing, and actual correction workers. A 320 ms lead-in and 960 ms tail surround each case. Consecutive cases drain outstanding work. The back-to-back and continuous cases deliberately put multiple turns within a single replay to expose backlog. Tests use no speaker output or capture hardware. Measure end-to-end playback and permission recovery separately in Live captions.

| Test | Per method | Workload |
|---|---:|---|
| Quick | 8 cases, about 44 s | Four conversational accents, two readings, silence and noise |
| Full | 29 cases, about 3 min 44 s | All 15 conversations, nine readings, short turn gaps, continuous speech over the 20 s boundary, noisy conversation, silence and noise |
| Endurance | 121 cases, about 14 min | All 101 readings, every conversation and the same stress cases |

Times describe the audio and padding. Model preparation and draining add time. Reversing method order on even rounds helps identify heat and cache effects. Each method starts in a fresh process group. The supervisor records completed trials after each run. A failed method cannot win and does not stop later ones. Late frames, review misses, and recognition errors stay visible. See [sample provenance](../Beta/Corpus/LICENSE.md).

### Read the results

- **First** measures from estimated acoustic onset to the first nonempty caption event. **Match** requires one of the opening four reference words among the first four displayed. A wrong early guess can still look fast on First.
- **Word lag** measures the last uninterrupted appearance of correctly matched words against the forced-alignment end of each word, floored at zero. It covers 92 aligned readings and their stress sequences. Check the aligned count beside it. Missing words are scored in word error rate (WER). The clock ends at caption emission, before SwiftUI draws the frame.
- **Final** is the last initial commitment after speech ends. **Settled** also includes the last completed review, even when nothing changed. P95 means the slow end of the measured distribution. Compare p95, update gaps and queue time alongside the median.
- **Edits** counts withdrawn words per 100 reference words. **Initial WER** is the first finalized transcript before review. **Final WER** is the edit distance after review divided by all reference words, ignoring case, punctuation and apostrophes. The report also groups by accent and workload. These are example-level probes. Read the text of any regression.
- **Audio passes** measures total audio submitted, divided by clip duration before padding. Review, fallback and voice-detection padding are included. A five-second input may still incur the encoder's fixed window cost. **Peak MiB** sums sampled resident memory across the worker group, so shared pages can be counted twice. **Setup** includes download, model loading and warm-up. It does not determine the winner.
- **Whisper stages** come from WhisperKit's native timings. Prediction is part of the decode loop. The compute options recorded in JSON are permission sets for Core ML. To confirm physical placement, profile the same method with Apple's [Core ML Instruments workflow](https://developer.apple.com/documentation/coreml/analyzing-a-core-ml-model-s-performance-in-xcode) and inspect an [MLComputePlan](https://developer.apple.com/documentation/coreml/mlcomputeplan).
- A **Try live** candidate needs at least two full or endurance runs and a valid control. It must avoid reliability issues, missed reviews, more overall or subgroup errors, new opening misses and a first-final regression over two percentage points. It must improve median first text and aligned word lag without raising their p95s, retain at least 98% of the reference's aligned word count, and stay within 200 ms of the reference's settled p95. If replay falls over 150 ms behind, rerun. These are conservative screening rules, not an automatic model switch.

### Mac-to-Mac comparison

Run the same release, clips, power mode, and test order on the M1 Max and the new Mac. First run Quick to install models. Connect power, disable Low Power Mode, and repeat Full on a cool machine. Then run Endurance on the finalists after normal work has warmed the machine. Compare first, word lag p95, final WER, retractions, peak memory and missed reviews. A faster encoder with unchanged word lag points to the decoder, buffering, or review queue. Faster initial captions with unchanged settled delay suggest using a dedicated first pass.

After automated testing, play an English webinar for 20 minutes. Pause the video, resume it, swap headphones, and verify that live text keeps up and the transcript remains readable. Try one technical call and a speaker whose accent you know well. Reject a faster method that changes a critical name, value, or negation more often, even if average WER improves.

### Terminal runs

The bundled interpreter accepts the same parameters as the app. Stop other beta sessions first.

```sh
cd "/Applications/Sunno Beta.app/Contents/Resources/engine"
./python/bin/python3 -B -m Beta.run --suite quick
./python/bin/python3 -B -m Beta.run --suite full --repeat 2 --methods control eou-whisper eou-tdt nemotron-whisper apple-whisper
./python/bin/python3 -B -m Beta.run --suite endurance --methods control window split gpu turbo
```

For personal examples add `--custom "$HOME/Sunno examples"`. Put one English WAV and a UTF-8 text reference with the same base name in that directory for each example. Use short clips, ideally 5 to 30 seconds, including product names, prices, accents and overlapping conversation. These run in addition to the built-in tests. Use `--output PATH` to choose the parent report directory. The CLI supports up to five repetitions and `--help` lists the method IDs.

## Research and next experiments

See [Apple silicon speech research](BETA-RESEARCH.md) for the design choices and follow-up experiments.


### Build verification

The command-line smoke check tests the transport and whether a review can finish on a hosted Mac. It allows up to 300 seconds for a review on a slow virtual machine. Live captions and every comparison in the app retain the 12-second review deadline. An expired review is a failure in the report. The model list in `Beta/model-files.json` pins the portable cache to public, versioned files and checksums. The native tests use the same importer.
