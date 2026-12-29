"""Puts native speakers' recordings into the private storage, or takes them out again.

    python scripts/voice_recordings.py list                          # what is there, and what is still missing
    python scripts/voice_recordings.py add FOLDER --speaker 7 --consent FORM.pdf --signed 2027-01-02
    python scripts/voice_recordings.py add FOLDER --computer --approved-by 7
    python scripts/voice_recordings.py remove --speaker 7            # the speaker has changed their mind
    python scripts/voice_recordings.py remove --clip president.ha

FOLDER holds files named as in Docs/RECORDING_GUIDE.md, such as ``president.ha.m4a``. It must be outside the
repository, and so must the form. A speaker is a number, never a name; the name is only on the form. With
``--computer`` the files are clips of a computer's voice that this native speaker has listened to and approved. In Igbo only
people's recordings are taken.

Only texts that are approved (``APPROVED`` in app/modules/ai/prepared_texts.py) are taken. The sound is only turned
into the format that InfoTrust plays. It goes to the storage of ``STORAGE_BACKEND`` and nowhere else: no speech
service gets it, and nobody's voice is copied or imitated. InfoTrust notices a change within five minutes.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import io
import json
import subprocess
import sys
import wave
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.modules.ai import prepared_texts as texts  # noqa: E402
from app.services import recordings, storage  # noqa: E402
from app.services.voice import plausible_speech_duration  # noqa: E402

TYPES = (".m4a", ".mp4", ".aac", ".mp3", ".ogg", ".opus", ".wav", ".3gp", ".amr", ".webm", ".flac")
QUIET, LOUD = 0.03, 0.999  # of the loudest there can be


class Refused(Exception):
    pass


def outside_the_repository(path: Path) -> Path:
    path = path.expanduser().resolve()
    if ROOT.parent in (path, *path.parents):
        raise Refused(f"{path} is inside the repository. Keep recordings and forms out of it.")
    return path


def as_wav(recording: Path) -> bytes:
    """One channel, 24,000 samples a second. Nothing else about the voice is changed."""
    try:
        done = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(recording),
                               "-vn", "-ar", "24000", "-ac", "1", "-f", "s16le", "pipe:1"], capture_output=True, timeout=60)
    except FileNotFoundError:
        raise Refused("the program ffmpeg is needed to read the recordings") from None
    if done.returncode or not done.stdout:
        raise Refused("this file could not be read as a recording")
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(24_000)
        writer.writeframes(done.stdout)
    return out.getvalue()


def problem_with(wav: bytes, text: str) -> str | None:
    with wave.open(io.BytesIO(wav)) as reader:
        samples = array.array("h", reader.readframes(reader.getnframes()))
        seconds = len(samples) / reader.getframerate()
    loudest = max(map(abs, samples), default=0) / 32768
    if loudest < QUIET:
        return "it is almost silent"
    if sum(abs(sample) >= LOUD * 32768 for sample in samples) > len(samples) / 1000:
        return "it is too loud and distorted"
    if seconds < len(text) / 30:
        return f"it lasts only {seconds:.1f} seconds, too short for this sentence"
    if not plausible_speech_duration(text, seconds):
        return f"it lasts {seconds:.0f} seconds, too long for this sentence"
    return None


def clips(folder: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in TYPES:
            continue
        clip = path.name[: -len(path.suffix)].lower()
        name, _, language = clip.rpartition(".")
        if name not in texts.spoken_texts(language):
            raise Refused(f"{path.name}: InfoTrust has no sentence with this name. See Docs/RECORDING_GUIDE.md.")
        if clip in found:
            raise Refused(f"{path.name}: there are two files for {clip}")
        found[clip] = path
    if not found:
        raise Refused(f"{folder} holds no recordings")
    return found


def write(store: storage.ObjectStorage, listed: dict[str, dict]) -> None:
    store.put_object(recordings.MANIFEST, json.dumps(listed, indent=1, sort_keys=True).encode(), "application/json")


def listing(store: storage.ObjectStorage) -> dict[str, dict]:
    try:
        return json.loads(store.get_object(recordings.MANIFEST))
    except storage.ObjectNotFound:
        return {}


def add(store: storage.ObjectStorage, folder: Path, about: dict, form: Path | None = None) -> list[str]:
    """All of them or none, so that nobody has to work out what is missing."""
    ready, problems = {}, []
    for clip, path in clips(outside_the_repository(folder)).items():
        name, _, language = clip.rpartition(".")
        text = texts.spoken_texts(language)[name]
        if not texts.approved(name, language):
            problems.append(f"{clip}: this text is not approved yet")
            continue
        if about["made_by"] == "computer" and language in recordings.PEOPLE_ONLY:
            problems.append(f"{clip}: no computer may speak {texts.LANGUAGES[language]}, only people")
            continue
        try:
            wav = as_wav(path)
        except Refused as error:
            problems.append(f"{clip}: {error}")
            continue
        if problem := problem_with(wav, text):
            problems.append(f"{clip}: {problem}")
        ready[clip] = wav, recordings.object_name(name, language), texts.code(name, language)
    if problems:
        raise Refused("Nothing was added.\n  " + "\n  ".join(problems))
    if form is not None:
        signed = outside_the_repository(form)
        sheet = signed.read_bytes()
        about = about | {"consent_sha256": hashlib.sha256(sheet).hexdigest()}
        store.put_object(f"{recordings.FOLDER}/consent/speaker-{about['speaker']}{signed.suffix.lower()}", sheet, "application/octet-stream")
    listed = listing(store)
    for clip, (wav, where, code) in ready.items():
        entry = {"code": code, "sha256": hashlib.sha256(wav).hexdigest(), **about}
        recordings.Recording.model_validate_json(json.dumps(entry))
        store.put_object(where, wav, "audio/wav")
        listed[clip] = entry
    write(store, listed)
    return sorted(ready)


def remove(store: storage.ObjectStorage, *, speaker: str | None = None, clip: str | None = None) -> list[str]:
    """The list first: from then on nothing plays it. The signed form is kept, as proof of what was agreed."""
    listed = listing(store)
    gone = [name for name, entry in listed.items() if name == clip or (speaker and entry.get("speaker") == speaker)]
    write(store, {name: entry for name, entry in listed.items() if name not in gone})
    for name in gone:
        first, _, language = name.rpartition(".")
        try:
            store.delete_object(recordings.object_name(first, language))
        except storage.ObjectNotFound:
            pass
    return sorted(gone)


def show(store: storage.ObjectStorage) -> None:
    usable = recordings.read_manifest(store)
    for language in texts.LANGUAGES:
        for name in texts.spoken_texts(language):
            entry, approved = usable.get(f"{name}.{language}"), texts.approved(name, language)
            if entry and approved and entry.code == texts.code(name, language):
                state = f"ready: speaker {entry.speaker}" if entry.made_by == "speaker" else f"ready: computer, approved by {entry.approved_by}"
            elif entry:
                state = "NOT USED: the text has changed or is not approved any more"
            else:
                state = "no recording yet" if approved else "the text is not approved yet"
            print(f"{name + '.' + language:<24}{state}")


def main(arguments: list[str] | None = None, store: storage.ObjectStorage | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("list")
    adding = steps.add_parser("add")
    adding.add_argument("folder", type=Path)
    adding.add_argument("--speaker", help="the speaker's number")
    adding.add_argument("--consent", type=Path, help="the signed form, as a photo or PDF")
    adding.add_argument("--signed", type=date.fromisoformat, help="the date on the form")
    adding.add_argument("--computer", action="store_true", help="clips of a computer's voice")
    adding.add_argument("--approved-by", help="the number of the native speaker who approved each of these clips")
    removing = steps.add_parser("remove")
    which = removing.add_mutually_exclusive_group(required=True)
    which.add_argument("--speaker")
    which.add_argument("--clip")
    options = parser.parse_args(arguments)
    try:
        if store is None:
            store = storage.build_storage_from_settings()
        if options.step == "list":
            show(store)
        elif options.step == "remove":
            gone = remove(store, speaker=options.speaker, clip=options.clip)
            print("\n".join(["Removed:", *gone]) if gone else "There was nothing to remove.")
        else:
            person = options.approved_by if options.computer else options.speaker
            if not (person or "").isdigit():
                raise Refused("Give the person's number, not a name: --speaker 7, or --computer --approved-by 7.")
            if options.computer:
                done = add(store, options.folder, {"made_by": "computer", "approved_by": person})
            elif not (options.consent and options.signed and options.signed <= date.today()):
                raise Refused("A recording needs the speaker's signed form: --consent FORM.pdf --signed 2027-01-02")
            else:
                done = add(store, options.folder, {"made_by": "speaker", "speaker": person, "consent_signed": options.signed.isoformat()},
                           options.consent)
            print("\n".join(["Added:", *done]))
    except (Refused, OSError, storage.StorageError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
