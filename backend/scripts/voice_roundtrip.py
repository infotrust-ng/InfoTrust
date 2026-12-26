"""Speak each fixed phrase, transcribe it back, and compare. Uses real keys and credits.

    python scripts/voice_roundtrip.py            # every experimental language
    python scripts/voice_roundtrip.py ig ha      # only these
    python scripts/voice_roundtrip.py ig --keep out/   # also save the audio for native speakers

A low score here means the voice is unusable. A high one does NOT mean it is right: the
same mistakes can be made both ways, so a native speaker must still listen to the audio.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.modules.ai.local_phrases import PHRASES  # noqa: E402
from app.modules.ai.providers.voice import VoiceProviderError  # noqa: E402
from app.modules.ai.spoken_language import read_language  # noqa: E402
from app.services.voice import build_voice_provider, pcm_to_wav  # noqa: E402

KEYS = ("greeting", "switched", "headline.insufficient_evidence", "headline.under_review", "ask.location", "caveat.high_impact")


def words(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))
    return re.findall(r"\w+", plain)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("languages", nargs="*", metavar="language", help="pcm, ha, yo or ig")
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    if unknown := set(args.languages) - set(PHRASES):
        parser.error(f"unknown language: {', '.join(sorted(unknown))}")
    settings, failed = get_settings(), False
    if args.keep:
        args.keep.mkdir(parents=True, exist_ok=True)
    listener = build_voice_provider(settings)
    for language in args.languages or list(PHRASES):
        speaker = build_voice_provider(settings, language)
        print(f"\n{language}: spoken by {speaker.provider} {speaker.tts_model}")
        scores = []
        for key in KEYS:
            text = PHRASES[language][key]
            try:
                audio = speaker.synthesize(text, language)
                wav = pcm_to_wav(audio.pcm, audio.sample_rate_hz)
                heard = listener.transcribe(wav, "audio/wav", None)
            except VoiceProviderError as error:
                print(f"  FAILED {key}: {error.code}")
                failed = True
                continue
            if args.keep:
                (args.keep / f"{language}-{key}.wav").write_bytes(wav)
            score = SequenceMatcher(None, words(text), words(heard.text)).ratio()
            scores.append(score)
            detected = read_language(heard.text, heard.language)[0] or "not reported"
            print(f"  {score:4.0%}  heard as {detected}\n        said:  {text}\n        heard: {heard.text}")
        if scores:
            print(f"  average {sum(scores) / len(scores):.0%} of words matched, tone marks ignored")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
