An English-only test build for Apple silicon. Sunno Beta installs beside Sunno and keeps its own preferences, model downloads and reports. It leaves the regular update channel alone.

1. Download the arm64 ZIP, unzip it and move **Sunno Beta.app** to Applications. Requires macOS 14 or newer. Apple Speech methods require macOS 26 and the English speech asset.
2. Open **Compare**. For a private test pack, click **Use interviews** and select the ZIP or its unzipped folder. Otherwise leave the built-in clips selected. Leave **All available methods** and **Quick** selected, then click **Run comparison**. The first run fetches model weights. Allow 12 GB of free space. The test uses included speech clips without opening the microphone.
3. Click **Open report** for the timing and accuracy breakdown. **Show in Finder** also reveals the matching results.json.
4. Choose **Live captions** to try a method with system audio, microphone or both. Stop a session before switching methods.

The archive uses Sunno’s local signing certificate. If Gatekeeper blocks the first launch, use System Settings > Privacy & Security > Open Anyway for Sunno Beta.

[Methods, research, and test plan](https://github.com/desigrit/sunno-macos/blob/v1.0.100.0-beta.1/docs/SUNNO-BETA.md)
