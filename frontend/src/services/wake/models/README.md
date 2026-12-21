# Hands-free wake models

| File | What it is | Source | Licence |
|---|---|---|---|
| `melspectrogram.onnx` | Turns audio into a mel spectrogram | [openWakeWord v0.5.1 release](https://github.com/dscripka/openWakeWord/releases/tag/v0.5.1), byte-identical (SHA-256 `ba2b0e0f…`) | **Not stated separately; see below** |
| `embedding_model.onnx` | Turns the spectrogram into speech features | openWakeWord v0.5.1 release, byte-identical (SHA-256 `70d16429…`); a re-implementation of Google's `speech_embedding` (Apache-2.0) | **Not stated separately; see below** |
| `infotrust.onnx` | Scores whether "InfoTrust" was said | Trained by the InfoTrust team (v2, 6 December 2026); training notes in the untracked `wakeword/` folder | InfoTrust's own |

openWakeWord's code is Apache-2.0. Its README also says "All of the included pre-trained
models are licensed under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0
International license", and does not say whether that covers the two feature models.
**Confirm their licence before a commercial or public launch.**

No voice recordings are stored here. Measured accuracy (v2, threshold 0.8, patience 3):
about 73% of wakes detected on unseen recordings and 0.9 false wakes per hour on synthetic
speech and noise. Real Nigerian conversation has not been measured.
