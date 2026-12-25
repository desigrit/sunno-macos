# Sunno for macOS

**Live captions for conversations, calls and videos on macOS.**

Choose your microphone, the audio playing on your Mac, or both.
Once you download a speech model, captioning works offline. Your audio stays on your Mac.

[Install](#installing) · [Mac latency](#caption-latency-on-macos) · [Model guide](#speech-models) · [Interview benchmarks](#interview-benchmarks) · [Windows app](https://github.com/desigrit/sunno)

![Sunno captioning a four-person conversation, with each speaker labelled](docs/screenshots/main.png)

## Why this exists

I kept missing things.

The end of a sentence when someone turned their head.
The name of the restaurant. The punchline everyone else laughed at. If you’ve ever nodded
along and hoped nobody would ask a follow-up question, you know why I built Sunno.

Sunno means “listen” in Hindi and Urdu.

## What it does

- **Follow a conversation.** Read the words as people speak. Speaker labels show who said what.
- **Caption both sides of a call.** Choose **Default input + system audio** to combine your microphone and playback in one transcript.
- **Watch a video.** Keep a strip of captions above the video in compact mode. Adjust the text size or copy a passage.
- **Read in another language.** Choose [Translate to](#spoken-language-and-translation) to translate each phrase as the speaker finishes it.
- **Save a conversation.** Start a [recording](#recording) to keep the audio and a transcript with timestamps.

## Caption latency on macOS

A few seconds of lag can cost me my turn to reply. With Whisper large-v3 on the [same interview clips](#interview-benchmarks),
the median delay from the end of a spoken word to its final appearance in the captions was
**5.5 seconds** on my M1 Max and **0.58 seconds** on my Windows PC with a Quadro RTX 8000.
I’m testing whether a streaming model can keep up with the speaker while Whisper corrects
mistakes without making me reread whole lines.

## Speech models

**Whisper small** runs faster than large-v3 on the M1 Max. On macOS 26 or later,
**Apple Speech + Whisper** starts live captions with Apple Speech while large-v3 loads
to check completed phrases.

![Sunno model guide. Windows x64 and Apple silicon offer Whisper base through large-v3. Windows ARM64 offers base and tiny. All three support Zipformer and Kroko.](docs/benchmarks/model-guide.svg)

For English on the CPU, **Kroko** adds punctuation and capitalization. **Zipformer** produces lowercase text.
Multilingual **Whisper** models let you select a language or use **Auto** to detect it.

[Model specifications and platform requirements](docs/benchmarks/README.md#model-specifications) · [Whisper processing time](#whisper-processing-time)

## Interview benchmarks

Sunno Beta replayed 18 English interview clips and two silence checks in real time, once
per method after warm-up. I tested 17 methods on Windows and 15 on macOS, including
experimental engines. The chart compares the ten methods that ran on both systems.

I measured **word latency** for 101 time-stamped words across six clips. The clock starts
when the speaker finishes a word and stops when that word appears and stays in the caption.
Only matched words count toward the median.

![Median word latency for ten shared methods. Whisper large-v3 matched 101 timed words on both systems. Nemotron Live took 672 ms on Windows and 675 ms on Mac, matching 96 and 97 words respectively.](docs/benchmarks/interview-comparison.svg)

With **Nemotron Live**, median word latency was almost identical on Windows (672 ms)
and Mac (675 ms). It matched 96 of the 101 timed words on Windows and 97 on Mac.
**Whisper large-v3** matched all 101 on both.

<details>
<summary>All 32 runs by platform</summary>

The rust bars show median word latency. The p95 column shows the 95th percentile.
The green bars show how many of the 101 timed words matched. In paired methods,
the first model supplies live captions and the second reviews completed phrases.

![All 17 Windows results ordered by median word latency. Distil-Whisper recorded 297 ms median latency and 683 ms at p95, matching 100 of 101 words.](docs/benchmarks/windows-runs.svg)

On Windows, Turbo + TensorRT had the lowest median word latency at 284 ms.
Parakeet + Turbo recorded 328 ms with fewer revisions, withdrawing 29 words per
100 reference words compared with 55 for Turbo + TensorRT.

![All 15 Mac results ordered by median word latency. Parakeet Live had the lowest median at 299 ms, with 79 matched words and one missing final caption.](docs/benchmarks/mac-runs.svg)

On the M1 Max, Parakeet + Whisper and Nemotron + Whisper both matched all 101 timed words.
Parakeet had lower median latency (381 vs 636 ms) and higher p95 latency (12.43 vs 1.28 seconds).
Both had two review timeouts.

</details>

[Methodology](docs/benchmarks/README.md) · [Aggregate results (CSV)](docs/benchmarks/interview-results.csv)

### Whisper processing time

<details>
<summary>Single-pass decoding on Intel, NVIDIA, Snapdragon and Apple silicon</summary>

These tests measure a single decode. The Windows and Mac tests used different clips and
settings, so compare models within each test. The interview benchmark above uses identical
audio across systems.

![Single-pass Whisper results. Small took 810 ms on a Core i9, 250 ms on a Quadro RTX 8000 and 370 ms through WhisperKit on an M1 Max. Snapdragon X Elite ran base in 519 ms in Balanced mode.](docs/benchmarks/whisper-decode.svg)

[Decode settings, memory measurements and Moonshine results](docs/benchmarks/README.md#reference-tests)

</details>

[Product decisions](#product-decisions-and-model-judgment) · [How I worked with AI](#how-i-worked-with-ai) · [What I pushed back on](#what-i-pushed-back-on)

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

**Choose a speech model.** Sunno downloads it on first use. Core ML compiles each
WhisperKit model for your Mac the first time you load it.

## Using Sunno

### Spoken language and translation

In the sidebar, expand **Language** and choose **Spoken language** to search by name. English is the default.
Choose a language to keep captions in it, or choose **Auto** on a multilingual Whisper model.
Auto shows the language it detects and waits for sustained speech before switching. English-only
models show English. Sunno remembers your preference when you return to a compatible model.

Choose **Translate to** to read completed phrases in another language. The first use downloads
a 638 MB translation model. Recognition and translation run on your device. Saved transcripts
keep the original words and timestamps alongside completed translations.

<details>
<summary>Speaker labels, updates and Apple Speech</summary>

### Everyday use

To follow a call, [enable system audio](#system-audio). Rename speakers and mark your
own lines so they stand out less. The timer shows how long you’ve been recording.
If sound stops arriving, Sunno shows “No audio”.

Use the chevron to collapse the sidebar. Sunno remembers your choice. To update,
choose **Check for Updates** in **Settings > Updates** or the **Sunno** menu.
See [release setup](docs/UPDATES.md) for the GitHub Actions build and signing workflow.

### Apple Speech and Whisper

Apple Speech streams captions on macOS 26 or later. macOS manages the speech model for
your chosen locale. **Apple Speech + Whisper** uses the languages both engines support.
It keeps the live text if a correction fails or arrives too late.

WhisperKit uses Core ML. To compare streaming with Whisper’s repeated passes over a growing
phrase, see the [streaming checks](docs/STREAMING.md).

</details>

<details>
<summary>Model picker and compact mode</summary>

![The model picker, with delay estimates and download sizes](docs/screenshots/models.png)

![Compact mode, showing only the last few lines](docs/screenshots/compact.png)

</details>

## It runs on your Mac. All of it.

Sunno recognizes speech and translates captions on your Mac. There’s no account or telemetry.
After setup you can turn off Wi-Fi and keep captioning. Your conversations are not being uploaded anywhere.

Sunno connects to download models and to check GitHub when you request an update.
Device names can reveal private details, so Sunno omits them from logs and uses an allowlist for diagnostic reports.

If you pin a speaker, their name and voice fingerprint are written to disk so Sunno can
recognize them next time. Sunno saves audio and transcripts only when you record.

## Product decisions and model judgment

Bringing Sunno to Mac meant checking the Windows choices again. The same model can behave differently on another computer, including how fast it runs and how certain it sounds.

### Tradeoffs I made

**Try fast captions followed by corrections.** I chose to add Apple Speech and an optional mode where Whisper checks its completed lines. The existing Whisper choices stayed available for comparison. Early words may help people follow along, but later changes can make them reread. Running both models also uses more memory and power. [Design and checks](docs/STREAMING.md)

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

I want to review the corrections on accented speech, names and technical terms. How often
does a second pass fix a word, and how often does it change a line I’ve already read?
I also want to measure memory and battery use over a full webinar.
[Streaming validation](docs/STREAMING.md#validation-of-the-030-comparison-build)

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

- **Caption delay depends on the model.** On the M1 Max, Whisper base and small took
  less than a second per [decode](#whisper-processing-time). Medium and large-v3 took longer.
  The picker starts with [M1 Max measurements](docs/MACOS-PORT.md) and updates the estimate
  after the model runs on your Mac.
- **Word confidence varies by engine.** Sunno hides the clarity score on Mac because the
  [same scoring rule](#tradeoffs-i-made) gave very different results on Windows and macOS.
- **Short turns can go unlabelled.** Speaker identification needs a few seconds of speech.
  It can miss quick exchanges or mistake one similar voice for another.
- **Room noise and overlapping speech** make it harder to pick out individual words.
  Move the microphone closer to the speaker when you can.

## Building

<details>
<summary>Build, package and test the Mac app</summary>

The build needs a macOS 26+ SDK for the Apple Speech helper. The app and existing Whisper
engines retain the macOS 13.3 runtime minimum. Native speech uses no cloud fallback. Apple
manages its model assets and may update them independently of Sunno.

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

### Streaming comparison build (0.3.0)

The 0.3.0 comparison build introduced two options on macOS 26 or later.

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

</details>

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

<details>
<summary>Source directories and implementation decisions</summary>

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

</details>

## Licence

MIT. See [LICENSE](LICENSE) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Sunno is free, and the source is public so you can read exactly what it does with your microphone
rather than taking my word for it.
