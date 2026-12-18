"""Raw 16 kHz mono s16le on stdin, newline-delimited status on stdout.

The TUI owns the microphone. EOF finalizes the last phrase. Audio and partial
transcripts live in memory and the Whisper model is loaded from disk only.
"""
import json
import queue
import sys
import threading
from pathlib import Path

RATE = 16000
FRAME = RATE // 10
MODEL = Path.home() / ".local/share/codex-dictation/models"
output_lock = threading.Lock()


def emit(**data):
    with output_lock:
        print(json.dumps(data), flush=True)


def read_audio(pending):
    import array
    import math
    # Start draining before importing Whisper so startup doesn't lose the first word.
    while True:
        raw = sys.stdin.buffer.read(FRAME * 2)
        if len(raw) < 2:
            break
        samples = array.array('h', raw[:len(raw) // 2 * 2])
        rms = math.sqrt(sum(x*x for x in samples) / len(samples))
        db = 20 * math.log10(max(1, rms) / 32768)
        emit(level=max(0, min(7, int((db + 59) / 6))))
        pending.put((samples, db))
    pending.put(None)


def run():
    audio = queue.Queue()
    threading.Thread(target=read_audio, args=(audio,), daemon=True).start()
    import numpy as np
    from faster_whisper import WhisperModel

    model = WhisperModel("small.en", device="cpu", compute_type="int8",
                         cpu_threads=8, num_workers=1,
                         download_root=str(MODEL), local_files_only=True)
    # Decode only the unfinished phrase. Prefer a short pause for the next cut.
    # During uninterrupted speech use word times to retain the unfinished tail.
    window = []
    last_preview = 0
    silence = 0
    voiced = False
    while True:
        item = audio.get()
        final = item is None
        if not final:
            samples, db = item
            window.append(samples)
            silence = silence + 1 if db < -44 else 0
            voiced |= db > -48
            if not voiced:
                window = window[-3:]
                continue
        commit = final or (len(window) >= 24 and silence >= 6)
        cut = not commit and len(window) >= 150
        if not (commit or cut):
            if len(window) - last_preview < 12 or not audio.empty():
                continue
        if not voiced:
            break
        pcm = np.concatenate(window).astype(np.float32) / 32768
        # Keep quiet microphones audible to the speech detector.
        pcm *= min(5.0, 0.8 / max(float(np.max(np.abs(pcm))), 0.001))
        segments, _ = model.transcribe(
            pcm, language="en", beam_size=3 if commit or cut else 1,
            word_timestamps=cut, condition_on_previous_text=False,
            vad_filter=True, vad_parameters={"min_silence_duration_ms": 450,
                                             "speech_pad_ms": 250, "threshold": 0.35},
        )
        segments = list(segments)
        text = " ".join(s.text.strip() for s in segments).strip()
        if cut:
            words = [w for s in segments for w in s.words if w.end <= 13.5]
            if words and words[-1].end > 1:
                text = "".join(w.word for w in words).strip()
                window = window[round(words[-1].end * 10):]
            else:
                window = []
            emit(commit=text)
            last_preview = 0
            voiced = bool(window)
            silence = 0
        elif commit:
            emit(commit=text)
            window = []
            last_preview = silence = 0
            voiced = False
        else:
            emit(partial=text)
            last_preview = len(window)
        if final:
            break
    emit(done=True)


if __name__ == "__main__":
    try:
        run()
    except BrokenPipeError:
        pass
    except Exception as exc:
        emit(error="Local Whisper failed (" + type(exc).__name__ + ")")
        raise
