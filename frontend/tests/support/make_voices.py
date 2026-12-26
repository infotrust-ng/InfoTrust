"""Makes the test voices in ../fixtures/voices with Flite 2.2 (Debian/Ubuntu package libflite1).

    python3 frontend/tests/support/make_voices.py OUTPUT_FOLDER

Only Flite's statistical voices are used: they generate every sound from a model. Its "kal"
voices are left out because they join pieces of a real person's recordings.
"""
import ctypes
import glob
import pathlib
import struct
import sys

LIB = "/usr/lib/x86_64-linux-gnu/"
RATE = 16000
# name: Flite voice, mean pitch in Hz, length of every sound. None: as the voice has it.
VOICES = {
    "slt": ("slt", None, None),
    "slt_high": ("slt", 230.0, 0.85),
    "rms": ("rms", None, None),  # deep in short words, about 80 Hz; ignores a pitch setting
    "rms_quick": ("rms", None, 0.75),
    "awb": ("awb", None, None),
    "awb_deep": ("awb", 85.0, 1.1),
}
WORDS = {"stop": "stop", "wait": "wait", "abeg_wait": "ah beg wait", "no": "no", "q1": "When is the governorship election?"}
HUMS = {"hum_mm": "pau m m m pau", "hum_mmhmm": "pau m m hh m m m pau"}


class Wave(ctypes.Structure):
    _fields_ = [("type", ctypes.c_char_p), ("rate", ctypes.c_int), ("count", ctypes.c_int),
                ("channels", ctypes.c_int), ("samples", ctypes.POINTER(ctypes.c_short))]


class Voice(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("features", ctypes.c_void_p)]


def library(name):
    return ctypes.CDLL(sorted(glob.glob(f"{LIB}lib{name}.so.*"))[0], mode=ctypes.RTLD_GLOBAL)


def main(folder):
    flite = library("flite")
    library("flite_usenglish")
    library("flite_cmulex")
    flite.flite_init()
    flite.flite_feat_set_float.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_float]
    flite.flite_text_to_wave.argtypes = [ctypes.c_char_p, ctypes.c_void_p]
    flite.flite_text_to_wave.restype = ctypes.POINTER(Wave)
    flite.flite_synth_phones.argtypes = [ctypes.c_char_p, ctypes.c_void_p]
    flite.flite_synth_phones.restype = ctypes.c_void_p
    flite.utt_wave.argtypes = [ctypes.c_void_p]
    flite.utt_wave.restype = ctypes.POINTER(Wave)
    for name, (source, pitch, length) in VOICES.items():
        register = getattr(library(f"flite_cmu_us_{source}"), f"register_cmu_us_{source}")
        register.restype = ctypes.POINTER(Voice)
        voice = register(None)
        # Flite hands out one shared voice, so each plain one is made before its variant.
        if length:
            flite.flite_feat_set_float(voice.contents.features, b"duration_stretch", length)
        if pitch:
            flite.flite_feat_set_float(voice.contents.features, b"int_f0_target_mean", pitch)
        said = {word: flite.flite_text_to_wave(text.encode(), voice) for word, text in WORDS.items()}
        said |= {hum: flite.utt_wave(flite.flite_synth_phones(phones.encode(), voice)) for hum, phones in HUMS.items()}
        for word, wave in said.items():
            wave = wave.contents
            assert (wave.rate, wave.channels) == (RATE, 1)
            (folder / f"{name}-{word}.s16le").write_bytes(struct.pack(f"<{wave.count}h", *wave.samples[:wave.count]))


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
