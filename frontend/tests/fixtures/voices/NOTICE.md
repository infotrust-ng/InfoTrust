# Test voices

These 42 clips are computer-made speech for the automatic tests. No person was recorded for them.
They are mono, 16 kHz, 16-bit little-endian samples without a header.

They were made with **Flite 2.2** (Carnegie Mellon University, http://cmuflite.org), from the
Ubuntu package `libflite1` 2.2-7build1, by `frontend/tests/support/make_voices.py`. The three
voices used are statistical ("clustergen") voices: every sound is generated from a model. Flite's
`kal` voices are not used, because they join pieces of a real person's recordings.

| Clip | Tool | Voice | Mean pitch | Length of sounds | Says |
|---|---|---|---|---|---|
| `slt-stop.s16le` | Flite 2.2 | `cmu_us_slt` | as it is | as it is | "stop" |
| `slt-wait.s16le` | Flite 2.2 | `cmu_us_slt` | as it is | as it is | "wait" |
| `slt-abeg_wait.s16le` | Flite 2.2 | `cmu_us_slt` | as it is | as it is | "abeg wait" (typed as "ah beg wait") |
| `slt-no.s16le` | Flite 2.2 | `cmu_us_slt` | as it is | as it is | "no" |
| `slt-q1.s16le` | Flite 2.2 | `cmu_us_slt` | as it is | as it is | "When is the governorship election?" |
| `slt-hum_mm.s16le` | Flite 2.2 | `cmu_us_slt` | as it is | as it is | "mmm" (sounds: m m m) |
| `slt-hum_mmhmm.s16le` | Flite 2.2 | `cmu_us_slt` | as it is | as it is | "mm-hmm" (sounds: m m hh m m m) |
| `slt_high-stop.s16le` | Flite 2.2 | `cmu_us_slt` | 230 Hz | × 0.85 | "stop" |
| `slt_high-wait.s16le` | Flite 2.2 | `cmu_us_slt` | 230 Hz | × 0.85 | "wait" |
| `slt_high-abeg_wait.s16le` | Flite 2.2 | `cmu_us_slt` | 230 Hz | × 0.85 | "abeg wait" (typed as "ah beg wait") |
| `slt_high-no.s16le` | Flite 2.2 | `cmu_us_slt` | 230 Hz | × 0.85 | "no" |
| `slt_high-q1.s16le` | Flite 2.2 | `cmu_us_slt` | 230 Hz | × 0.85 | "When is the governorship election?" |
| `slt_high-hum_mm.s16le` | Flite 2.2 | `cmu_us_slt` | 230 Hz | × 0.85 | "mmm" (sounds: m m m) |
| `slt_high-hum_mmhmm.s16le` | Flite 2.2 | `cmu_us_slt` | 230 Hz | × 0.85 | "mm-hmm" (sounds: m m hh m m m) |
| `rms-stop.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | as it is | "stop" |
| `rms-wait.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | as it is | "wait" |
| `rms-abeg_wait.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | as it is | "abeg wait" (typed as "ah beg wait") |
| `rms-no.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | as it is | "no" |
| `rms-q1.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | as it is | "When is the governorship election?" |
| `rms-hum_mm.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | as it is | "mmm" (sounds: m m m) |
| `rms-hum_mmhmm.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | as it is | "mm-hmm" (sounds: m m hh m m m) |
| `rms_quick-stop.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | × 0.75 | "stop" |
| `rms_quick-wait.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | × 0.75 | "wait" |
| `rms_quick-abeg_wait.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | × 0.75 | "abeg wait" (typed as "ah beg wait") |
| `rms_quick-no.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | × 0.75 | "no" |
| `rms_quick-q1.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | × 0.75 | "When is the governorship election?" |
| `rms_quick-hum_mm.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | × 0.75 | "mmm" (sounds: m m m) |
| `rms_quick-hum_mmhmm.s16le` | Flite 2.2 | `cmu_us_rms` | as it is | × 0.75 | "mm-hmm" (sounds: m m hh m m m) |
| `awb-stop.s16le` | Flite 2.2 | `cmu_us_awb` | as it is | as it is | "stop" |
| `awb-wait.s16le` | Flite 2.2 | `cmu_us_awb` | as it is | as it is | "wait" |
| `awb-abeg_wait.s16le` | Flite 2.2 | `cmu_us_awb` | as it is | as it is | "abeg wait" (typed as "ah beg wait") |
| `awb-no.s16le` | Flite 2.2 | `cmu_us_awb` | as it is | as it is | "no" |
| `awb-q1.s16le` | Flite 2.2 | `cmu_us_awb` | as it is | as it is | "When is the governorship election?" |
| `awb-hum_mm.s16le` | Flite 2.2 | `cmu_us_awb` | as it is | as it is | "mmm" (sounds: m m m) |
| `awb-hum_mmhmm.s16le` | Flite 2.2 | `cmu_us_awb` | as it is | as it is | "mm-hmm" (sounds: m m hh m m m) |
| `awb_deep-stop.s16le` | Flite 2.2 | `cmu_us_awb` | 85 Hz | × 1.1 | "stop" |
| `awb_deep-wait.s16le` | Flite 2.2 | `cmu_us_awb` | 85 Hz | × 1.1 | "wait" |
| `awb_deep-abeg_wait.s16le` | Flite 2.2 | `cmu_us_awb` | 85 Hz | × 1.1 | "abeg wait" (typed as "ah beg wait") |
| `awb_deep-no.s16le` | Flite 2.2 | `cmu_us_awb` | 85 Hz | × 1.1 | "no" |
| `awb_deep-q1.s16le` | Flite 2.2 | `cmu_us_awb` | 85 Hz | × 1.1 | "When is the governorship election?" |
| `awb_deep-hum_mm.s16le` | Flite 2.2 | `cmu_us_awb` | 85 Hz | × 1.1 | "mmm" (sounds: m m m) |
| `awb_deep-hum_mmhmm.s16le` | Flite 2.2 | `cmu_us_awb` | 85 Hz | × 1.1 | "mm-hmm" (sounds: m m hh m m m) |

`rms` ignores a pitch setting, but is deep by itself in short words (about 80 Hz).

## Flite licence

```
                  Language Technologies Institute
                     Carnegie Mellon University
                      Copyright (c) 1999-2017
                        All Rights Reserved.

  Permission is hereby granted, free of charge, to use and distribute
  this software and its documentation without restriction, including
  without limitation the rights to use, copy, modify, merge, publish,
  distribute, sublicense, and/or sell copies of this work, and to
  permit persons to whom this work is furnished to do so, subject to
  the following conditions:
   1. The code must retain the above copyright notice, this list of
      conditions and the following disclaimer.
   2. Any modifications must be clearly marked as such.
   3. Original authors' names are not deleted.
   4. The authors' names are not used to endorse or promote products
      derived from this software without specific prior written
      permission.

  CARNEGIE MELLON UNIVERSITY AND THE CONTRIBUTORS TO THIS WORK
  DISCLAIM ALL WARRANTIES WITH REGARD TO THIS SOFTWARE, INCLUDING
  ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS, IN NO EVENT
  SHALL CARNEGIE MELLON UNIVERSITY NOR THE CONTRIBUTORS BE LIABLE
  FOR ANY SPECIAL, INDIRECT OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
  WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN
  AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
  ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
  THIS SOFTWARE.
```
