# Sunno for macOS

**Live captions for the conversation in front of you, running entirely on your own Mac.**

[Interview benchmarks](#interview-benchmarks) · [Model guide](#speech-models) · [Whisper processing time](#whisper-processing-time) · [Windows app](https://github.com/desigrit/sunno)

![Sunno captioning a four person conversation, with each speaker labelled](docs/screenshots/main.png)

---

## Why this exists

I kept missing things.

Not the big things. I hear those. It is the small ones that go past: the end of a sentence when
someone turns their head, the name of the restaurant, the punchline everyone else laughs at. You
nod along and hope nobody asks a follow up question. If you have done that, you already know why
this app exists.

Sunno means "listen" in Hindi and Urdu.

Read about the [product decisions and model judgment](#product-decisions-and-model-judgment),
[how I worked with AI](#how-i-worked-with-ai), and [what I pushed back on](#what-i-pushed-back-on).

This is the Mac version of [Sunno](https://github.com/desigrit/sunno), which started on Windows.

Release 1.0.95.0 matches the Windows release number. The macOS bundle version is 1.0.95.
Collapse the speaker and model sidebar using the top-right chevron. It becomes a slim rail with an expand arrow, and Sunno remembers your choice.
The Apple Speech + Whisper mode starts captions while Whisper prepares corrections in the
background. Cached model loading and deferred startup work help the engine become ready
sooner. Update from Settings or the Sunno menu. See
[release setup](docs/UPDATES.md) for the GitHub Actions build and signing workflow.

## What it does

### Interview benchmarks

With **Whisper large-v3**, median word lag was **575 ms** on a Quadro RTX 8000 and
**5,495 ms** on an M1 Max, a **9.6×** difference. With **Nemotron Live**, the medians
were just **3 ms** apart.
Nemotron processes speech in 560 ms chunks and carries context from one chunk to the next.

![Median stable word lag for ten shared methods. Whisper large-v3 matched 101 timed words on both systems. Nemotron Live took 672 ms on Windows and 675 ms on Mac, matching 96 and 97 words respectively.](docs/benchmarks/interview-comparison.svg)

Sunno Beta replayed the same 18 English interview excerpts and two silence checks in real time
on both machines, once per method after warm-up. Word lag runs from the end of a spoken word
until it stays in the caption. Six excerpts supplied 101 timed words. The counts show how
many matched and contributed to each result.

<details>
<summary><strong>All 32 runs</strong> · First caption, median and p95 word lag, edits and missed reviews</summary>

#### Windows on the Quadro RTX 8000

**Whisper Turbo with TensorRT** delivered the first caption in **563 ms** and settled words
in **284 ms** at the median. **Parakeet + Turbo** settled words in **328 ms** and withdrew
29 words per 100 reference words, compared with 55 for Turbo with TensorRT.

![All 17 Windows results ordered by median word lag. Distil-Whisper recorded 297 ms median lag and 683 ms at p95, matching 100 of 101 words.](docs/benchmarks/windows-runs.svg)

#### macOS on the M1 Max

**Parakeet + Whisper** and **Nemotron + Whisper** both matched all 101 timed words.
Parakeet had the shorter median lag (**381 vs 636 ms**), but the order reversed at the
95th percentile (**12.43 vs 1.28 seconds**). Both had two reviews time out.

![All 15 Mac results ordered by median word lag. Parakeet Live had the lowest median at 299 ms, with 79 matched words and one missing final caption.](docs/benchmarks/mac-runs.svg)

In a pairing, the first model supplies live captions and the second checks completed phrases.
The p95 mark shows the delay by which 95% of matched words had settled.

</details>

[How the benchmark works](docs/benchmarks/README.md) ·
[All 32 results as CSV](docs/benchmarks/interview-results.csv)

### Speech models

Open **Speech model** in the sidebar. The regular releases offer the models below.
Sunno Beta tests additional engines and ways of combining them.

![Sunno model guide. Windows x64 and Apple silicon offer Whisper base through large-v3. Windows ARM64 offers base and tiny. All three support Zipformer and Kroko.](docs/benchmarks/model-guide.svg)

- **For multilingual speech**, choose Whisper and set a language or use **Auto**. On Windows x64,
  Whisper uses the CPU or an NVIDIA GPU. Native ARM64 uses ONNX Runtime GenAI. Apple silicon
  uses WhisperKit with Core ML.
- **For lightweight English captions**, Kroko includes capitalization and punctuation. Zipformer
  produces lowercase text. Both stream on the CPU.
- **For Apple Speech + Whisper**, Apple provides the live words and large-v3 checks completed
  phrases. Choose a language both support.

[Model specs and platform requirements in text](docs/benchmarks/README.md#model-specifications)

### Whisper processing time

<details>
<summary>Compare single-pass decoding on Intel, NVIDIA, Snapdragon and Apple silicon</summary>

A shorter decode leaves more time for the next update. Live caption delay also depends on
when Sunno starts decoding and how often it revises a phrase.

![Single-pass Whisper results. Small took 810 ms on a Core i9, 250 ms on a Quadro RTX 8000 and 370 ms through WhisperKit on an M1 Max. Snapdragon X Elite ran base in 519 ms in Balanced mode.](docs/benchmarks/whisper-decode.svg)

The Windows and Mac tests used different clips and settings. Compare models within a test.
The interview benchmark above uses identical audio across machines.

[Decode settings, memory measurements and Moonshine results](docs/benchmarks/README.md#reference-tests)

</details>

### Spoken language and translation

In the sidebar, expand **Language** and choose **Spoken language** to search by name. English is the default.
Choose a language to keep captions in it, or choose **Auto** on a multilingual Whisper model.
Auto shows the language it detects and waits for sustained speech before switching. English-only
models show English. Sunno remembers your preference when you return to a compatible model.

Choose **Translate to** to read completed phrases in another language. The first use downloads
a 638 MB translation model. Recognition and translation run on your device. Saved transcripts
keep the original words and timestamps alongside completed translations.


Point it at a microphone and it writes down what people are saying, as they say it. Put it near
the table at dinner, beside you in a meeting, or pass a small mic to whoever is talking.

- **Captions what your Mac is playing,** which covers video calls, YouTube, podcasts, films.
  There is no equivalent of Windows' loopback capture here, so Sunno uses ScreenCaptureKit and
  explains itself before macOS asks. See [System audio](#system-audio) below.
- **Labels who is speaking.** A four way conversation reads like a conversation instead of one
  long paragraph. Rename anyone, and mark which one is you so your own lines step back.
- **Shows how long you have been recording,** and says "No audio" rather than counting on
  cheerfully when sound stops arriving. A clock that keeps climbing over a dead microphone is
  the one failure this app can least afford.
- **Handles accented speech well**, which is why the engine is Whisper rather than something
  faster.
- **Saves a conversation when you want one.** Press record and Sunno writes the audio and its
  transcript to your Mac when you stop, with speaker labels and timestamps. Nothing is
  recorded unless you ask, the folder is not even created until the first save, and nothing is
  uploaded either way. See [Recording](#recording).
- **Compact mode**, always on top, adjustable text size, and you can select and copy any part of
  the transcript. Hover an uncertain word to see how confident the model was.

## It runs on your Mac. All of it.

This matters more than any feature.

Captioning apps usually stream your microphone to a company's servers. That means the
conversation at your dinner table, with your family in it, leaves your house. People who have not
thought about it will still feel it, and they are right to.

Sunno does the recognition on your own machine. No account, no sign in, no telemetry, no server
to send anything to. Turn off your Wi-Fi and it works exactly the same. The people around you are
not being uploaded anywhere, and you can tell them so honestly.

Sunno downloads speech models when you choose them. It also contacts GitHub when you click
**Check for Updates** in **Settings > Updates** or the **Sunno** menu. Update checks are manual;
audio and transcripts are never included. Captioning works offline once a model is downloaded.

Two things get written to disk, and both are yours: a pinned speaker's name and voice
fingerprint, so Sunno recognises them next time, and any recording you deliberately make.

Two things it deliberately does not do. Device names never reach a log or the diagnostics
export: a capture device called "Headset (R-Phonak hearing aid)" tells the reader that the user
wears a hearing aid, which is health information arriving through a field nobody thinks of as
sensitive. And the diagnostics report is built as an allow-list rather than a filter, because a
filter has to anticipate every category of secret and an allow-list only emits what somebody
deliberately put on it.

## Product decisions and model judgment

Bringing Sunno to Mac meant checking the Windows choices again. The same model can behave differently on another computer, including how fast it runs and how certain it sounds.

### Tradeoffs I made

**Try fast captions followed by corrections.** I chose to add Apple Speech and an optional mode where Whisper checks its completed lines. The existing Whisper choices stayed available for comparison. Early words may help people follow along, but later changes can make them reread. Running both models also uses more memory and power. The comparison build exists; better speed or accuracy still needs to be demonstrated. [Design and checks](docs/STREAMING.md)

**Keep old corrections from delaying new speech.** Sunno handles live captions and corrections separately. Only two corrections can wait at once, and work more than 12 seconds old is skipped. If a correction fails, the first caption stays. We give up some possible improvements to keep the conversation moving. A late correction also cannot bring back cleared captions or overwrite a speaker edit. [Correction rules](docs/STREAMING.md#what-changed)

**Hide a confidence score that does not travel well.** We checked the same three clips with the same small model on Windows and Mac. Using the Windows scoring rule, one clip scored 89 on Windows and 100 on Mac; another scored 0 and 48. That made the Mac sound more reassuring without showing that its words were more accurate.

The Mac clarity badge stays hidden until we can check a new scoring rule. Three clips exposed the problem but were too few to establish a replacement. Even on Windows, this score reflects the model's confidence, not the chance that every word is correct. [The comparison](docs/MACOS-PORT.md#the-clarity-score-does-not-transfer-unchanged)

### How I worked with AI

I asked whether Sunno was making good use of the Mac's hardware, including the M1 Max I could test. AI helped investigate, change the code and check that captions stayed in order when corrections arrived.

I chose changes that process new audio without repeatedly redoing earlier work where possible, adjust update timing to the computer, and let me compare two captioning approaches in the same app. I left another way to run the models, called MLX, for a later comparison.

### What I pushed back on

I questioned whether we were getting enough from the hardware. I wanted to test changes on the older M1 Max too, rather than assume results from a newer chip would carry over.

Keeping the existing models made comparison possible. Getting a new mode to run was a useful first step, but it was not enough to make it the default.

### What I would measure next

I would use the same accented speech, names, technical terms and long webinar turns across the available modes. I want to compare delay, word errors, useful corrections, distracting changes, memory and battery use.

The next question is which captions people can comfortably follow. The [current checks](docs/STREAMING.md#validation-of-the-030-comparison-build) cover software behavior and note hardware checks that were skipped; they do not establish which mode is best.

## Installing

Apple Silicon, macOS 13.3 or later.

**[Download Sunno for macOS](https://github.com/desigrit/sunno-macos/releases/latest)**, about
154 MB. Unzip it and drag **Sunno** to your Applications folder. It carries its own Python and
speech service, so there is nothing else to install.

**The first time you open it, macOS will refuse.** It will say Sunno "cannot be opened because
Apple cannot check it for malicious software", which means only that this build is not notarised.
To get past it:

1. **System Settings → Privacy & Security**
2. Scroll to the bottom. There is a line about Sunno being blocked, and a button: **Open Anyway**
3. Open Sunno again

You only do that once. There is no way around it short of an Apple Developer Program membership,
and macOS 15 removed the Control-click shortcut that used to skip it. If you would rather not
trust a build you cannot verify, that is a reasonable position. The source is all here, and
[building it yourself](#building) takes a few minutes.

**Two permissions.** Sunno asks for the microphone the first time you record. For captioning what
your Mac is *playing* (a call, a film, a video), it also needs **Privacy & Security → Screen &
System Audio Recording**, and macOS never prompts for that one. Switch Sunno on there yourself
and reopen it. The app explains this at the point you need it.

**Then pick a model**, which downloads it. `small` is the one to choose: accurate enough for most
rooms and comfortably ahead of the conversation. The first launch after a download sits on
"Loading the model" for a minute or so while Core ML compiles it for your particular Mac. That
happens once per model and never again.

![The model picker, with delay estimates and download sizes](docs/screenshots/models.png)

Compact mode keeps the captions on top of whatever you are doing, and nothing else:

![Compact mode, showing only the last few lines](docs/screenshots/compact.png)

## Building

### Streaming comparison build (0.3.0)

The speech-model picker now offers two additional choices on macOS 26 or later:

- **Apple Speech**: on-device English streaming with provisional and final captions.
  macOS installs its English model when you select this option. Availability is checked on
  the device; if setup fails, choose a Whisper model or retry setup.
- **Apple Speech + Whisper**: the same live captions, followed by optional large-v3 corrections
  in place. It needs both models and uses more memory and power. Corrections never block the
  live recognition worker. At most two corrections wait in the queue; corrections more than
  12 seconds old are skipped, leaving the native caption intact.

Existing Whisper choices remain available for comparison and existing preferences are kept.
Zipformer and Kroko now maintain recognition state across updates. All engines receive
causally conditioned audio, so earlier samples are not changed by later words. Whisper still
re-decodes an utterance snapshot; it is not a stateful streaming model.

Update cadence adapts to measured decode time. Streaming starts with a 160 ms cadence;
snapshot engines start at 450 ms, backing off under load up to 1.5 seconds. These are scheduling
intervals, **not measured caption delays**. The existing silence endpoint remains 520 ms.
Use `--fixed-timing` when testing a fixed cadence from the command line.

The build needs a macOS 26+ SDK for the Apple Speech helper. The app and existing Whisper
engines retain the macOS 13.3 runtime minimum. Native speech uses no cloud fallback. Apple
manages its model assets and may update them independently of Sunno.

Validation and comparison instructions: [streaming checks](docs/STREAMING.md).

```bash
git clone https://github.com/desigrit/sunno-macos.git
cd sunno-macos
./scripts/setup-engine.sh          # the Python engine, in a .venv
brew install xcodegen && xcodegen generate && open Sunno.xcodeproj
```

To build the distributable app rather than a development one:

```bash
./scripts/package-app.sh           # -> dist/Sunno.app and the zip beside it
./scripts/publish-release.sh       # -> attaches the zip to the GitHub release
```

`package-app.sh` produces an app that does not need this repository, a `.venv`, Homebrew or even
Xcode's Command Line Tools on the machine that runs it: it downloads a relocatable Python, puts
it inside the bundle with the engine, and signs the whole thing. Speech models stay out of it and
download on first use, which is the difference between an 80 MB download and a 5 GB one.

`publish-release.sh` replaces the asset on an existing release rather than making a new one, so
the download link never changes.

The README's screenshots are produced by attaching the app to a stand-in engine:

```bash
./scripts/demo-engine.py &                    # serves a scripted conversation
SUNNO_ATTACH=1 open -a dist/Sunno.app         # so the app does not start a real one
```

`SUNNO_ATTACH=1` also works with the real engine run by hand, which is the easier way to watch
its latency figures and speaker ids while using the app.

**The demo engine exists because speaker labelling cannot be demonstrated with synthesised
speech.** Measured with the CAM++ embeddings the app actually uses, macOS `say` voices score
0.586 mean cosine similarity to themselves and 0.487 to each other, distributions that overlap
almost completely, because they all come out of one synthesiser and the model was trained to
separate humans. No threshold works, and there is no arrangement of `say` voices that produces
a four-speaker screenshot. It lives in `scripts/`, which `package-app.sh` does not copy, so
code that can invent captions cannot reach an app that people trust to tell them what was said.

`project.yml` is the source of truth and the `.xcodeproj` is generated rather than committed: a
pbxproj conflicts on every branch and nobody reviews it, where forty lines of YAML can be read in
a pull request.

**Sign it with a real identity, even for a private build.** macOS ties a permission grant to the
signing identity, so an ad-hoc signature loses its microphone and screen recording permissions on
every rebuild. That reads as a permissions bug and is not one. A self-signed development
certificate is enough, because the grant keys to the certificate rather than to the binary.

Run the engine on its own, which is useful for testing without the app:

```bash
./.venv/bin/python -m server.app --list-devices
./.venv/bin/python -m server.app --model base
```

Two checks run on a bare Python, with no venv and no Xcode. They read text.

```bash
python3 tests/test_swift_protocol.py
python3 tests/test_theme_parity.py
```

The first reads the engine's own source, extracts every event it can emit, and compares that
against `Protocol/Events.swift` in both directions: sixteen event types, forty-one wire fields
and the device list. A wire name that differs by an underscore compiles cleanly in Swift and then
decodes to nil, which on a caption means a line with no speaker and no clarity, so the feature
looks broken rather than misspelt. It does not carry its own copy of the schema and it must not
grow one.

The second compares `Theme.swift` against the Windows app's `App.xaml`. It is the only check here
that needs the other repository, and it reports a skip rather than a pass when there is no
checkout to compare against. Clone `desigrit/sunno` beside this one, or set `SUNNO_WINDOWS_REPO`.

## Recording

Press the record button, left of the compact-mode button. Sunno writes the audio and its
transcript when you stop.

```
~/Sunno/Recordings/Recording/
  audio.m4a         AAC, 16 kHz mono, about 23 MB an hour
  transcript.json   speakers, timings, per word offsets
  transcript.txt    plain text with speaker labels and timestamps
```

Change the folder in Settings. A few things worth knowing:

- **Nothing is written until you press record.** The folder is not created until the first
  save, so an install that never records leaves no trace.
- **Not in Documents, on purpose.** macOS offers to sync Desktop and Documents into iCloud
  Drive, and it is switched on for a great many people who never chose it deliberately. A
  recording of a meeting, made by an app whose whole claim is that conversations stay on the
  machine, should not be uploaded because of a setting nobody read.
- **A recording ends when you stop it or quit Sunno, and not before.** Pausing, swapping
  microphone, changing speech model and a dropped USB cable are all gaps inside one recording
  rather than the end of it.
- **An interrupted recording is finished on the next launch** rather than lost. Audio is
  appended as it arrives and each line is written as it is decoded, so a process that dies
  mid-meeting costs you the sentence being spoken and nothing more.
- **The audio is the recogniser's own 16 kHz mono stream**, tapped before any conditioning.
  Right for speech and not archival, but it does mean the audio and the transcript can never
  disagree, because they are the same samples.

The m4a is produced by `afconvert`, which every Mac already has, so nothing has to be
installed and the app carries no encoder of its own.

## System audio

Choose **Default input + system audio** in the audio menu to caption both sides of a call.
Sunno mixes your default microphone and audio playing on your Mac into one transcript.
If you record, the recording includes the same mix.

Input switching keeps the speech engine, captions and active recording alive.
Choose `macOS default (Input)` to follow the Mac's default microphone, or select a
named microphone to pin that device. System audio remains `System audio (this Mac)`
because it captures application audio, not one output device. See
[audio recovery and real-Mac checks](docs/AUDIO-RECOVERY.md) for behavior, automated
coverage and the hardware tests that still need a Mac.

macOS has no equivalent of the Windows loopback capture, and it files system audio under the
screen recording permission. So the app says, in its own words and before the system asks, that
it needs that permission because that is where the audio lives and that no picture of your screen
is read or kept.

Two things are worth knowing, because both surprised me:

- **macOS never prompts for screen recording.** It denies the request and adds the app to the
  list in Privacy & Security silently. You have to switch Sunno on there yourself and reopen it.
  The app says so rather than leaving you waiting for a dialog that is not coming.
- Choosing **System audio (this Mac)** in the device menu is all there is to it after that. It
  appears alongside the microphones.

## Honest about what it cannot do

No captioning system is perfect, and anyone who tells you otherwise is selling something.

- **The bigger models still lag.** On an M1 Max, Whisper base and small both stayed under
  one second per pass. Medium and large-v3 took longer. See the [processing times](#whisper-processing-time)
  for each model. Zipformer and Kroko stream as you speak.

  `small` is the sweet spot: accurate enough for most rooms and comfortably ahead of the
  conversation. `large-v3` is the most accurate on accented speech and you will see it arrive
  late.

  **The delay estimates in the model picker are the measured ones**, taken on an M1 Max, and
  they match the [WhisperKit measurements](#whisper-processing-time). They are not rescaled for a faster Mac, because the
  benchmark the app has measures the processor and says nothing about the Neural Engine,
  so a newer machine is quoted these figures until it has run the model once, after which the
  picker quotes what that machine has actually been seen doing.
  [`docs/MACOS-PORT.md`](docs/MACOS-PORT.md) has the measurements behind it.
- **The clarity score is off on this engine.** It is hidden rather than shown wrong: WhisperKit
  reports the confidence Whisper had in a different range from the Windows build, so the badge
  stays away until the mapping is re-derived rather than telling you that you were heard more
  clearly than you were.
- **Microphone placement matters more than the model.** Moving from a distant tabletop mic to a
  close talking one is worth roughly twice the accuracy, which is more than any model change
  available.
- **Speaker labels are best effort.** Short turns like "yeah" or "okay, fine" are left unlabelled
  rather than guessed at, because embeddings need two to three seconds of speech to be
  dependable. Naming the people you talk to most is the single biggest improvement.
- **Overlapping speech degrades badly.** When two people talk at once, single channel recognition
  of any kind struggles.

It is a tool for catching more of what is said, not a court transcript. Used that way, it is
genuinely useful.

## How it fits together

```
microphone ─┐                                    ┌─ WhisperKit, on the Neural Engine
            ├─► resample 16 kHz ─► Silero VAD ─►─┤                                  ─► SwiftUI app
system audio┘   (ScreenCaptureKit)               └─ CTranslate2, on the processor
```

A disposable Swift service owns capture; the Python engine supervises it and does recognition.
A SwiftUI app displays the results and talks to the engine
over a local WebSocket. They are separate processes on purpose: a crash in inference leaves the
window alive and reconnecting instead of taking the app down mid-conversation.

| Directory | Contents |
|---|---|
| `Sunno/` | The macOS app: SwiftUI views, the socket, the window chrome |
| `server/` | Python engine: capture, VAD, recognition, speaker labelling |
| `ui/` | Browser client, for the phone or handheld route |
| `whisperkit-service/` | Swift decode service, so Whisper reaches the Neural Engine |
| `capture-service/` | Isolated Core Audio and ScreenCaptureKit capture with stable device identity |
| `scripts/` | Engine setup, packaging, releasing, screenshots |
| `docs/HANDOVER.md` | The full state of the work: what is built, measured, parked and next |
| `docs/MACOS-PORT.md` | The decisions, the evidence, and what is still unverified |
| `docs/macos-mockup.html` | The approved interface, screen by screen |

**The engine is vendored here rather than shared.** This repository clones, builds and runs on
its own, with no second checkout and no submodule, because two projects that cannot be built
independently are one project in a trenchcoat. The cost is that `server/` exists in both
repositories, and an improvement that belongs to both is pushed to both. That is a deliberate
trade: a little duplication against a build that never depends on someone else's release.

Some of what is vendored is inert here. `loopback.py` is WASAPI and `cuda_setup.py` is NVIDIA, so
neither runs on a Mac; both are kept so the two copies stay easy to diff.

### Decisions worth knowing before changing things

**The transcript is AppKit, not SwiftUI.** `CaptionTextView` wraps an `NSTextView` because
hovering a word to see how confident the model was needs hit-testing that SwiftUI's `Text` cannot
do. It also has to report its own height, because an `NSTextView` outside a scroll view has none
and every caption lays out at zero.

**Uncertain words carry three signals, not one.** Grey, italic and an underline. Colour alone
would fail Differentiate Without Color, and this is the last app that should lean on hue.

**Settings is a separate window**, because Command comma has to open something on macOS. This is
the one deliberate departure from the Windows shape; the rest is the same.

**Compact mode lowers the window minimum before shrinking, and raises it after expanding.** In
the other order the window silently refuses the resize.

**`speaker_merged` and `speaker_deleted` are handled before the roster that follows them.** The
engine guarantees that ordering deliberately. Handle them the other way round and captions keep
the name of somebody the user just asked the app to forget.

**There is no AccentColor asset, on purpose.** Without one, `Color.accentColor` follows the system
accent the user chose. The brand teal lives in `Theme.ink` and is used only for the mark.

## Licence

MIT. See [LICENSE](LICENSE) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Sunno is free, and the source is public so you can read exactly what it does with your microphone
rather than taking my word for it.
