#!/usr/bin/env python3
"""Build voice track (per-sentence clips delayed to timeline), synth BGM (124 BPM Am-F-C-G), mix."""
import json, os, subprocess, wave
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
AUDIO = os.path.join(BASE, "audio")
SR = 44100
T = json.load(open(os.path.join(BASE, "timing.json")))
DUR = T["total"]

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1500:]); raise SystemExit(1)

# ---------- 1. voice track via ffmpeg adelay + amix ----------
def build_voice():
    inputs = []
    for s in T["sentences"]:
        inputs += ["-i", os.path.join(BASE, s["mp3"])]
    n = len(T["sentences"])
    parts = []
    for i, s in enumerate(T["sentences"]):
        ms = int(round(s["start"] * 1000))
        parts.append(f"[{i}:a]aresample={SR},aformat=channel_layouts=stereo,adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:duration=longest:normalize=0,apad=whole_dur={DUR},atrim=0:{DUR}[v]"
    fc = ";".join(parts + [mix])
    out = os.path.join(AUDIO, "voice.wav")
    run(["ffmpeg", "-y"] + inputs + ["-filter_complex", fc, "-map", "[v]", "-t", str(DUR), out])
    return out

# ---------- 2. synth BGM ----------
def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12.0)

def synth_music():
    bpm = 124.0
    beat = 60.0 / bpm
    eighth = beat / 2
    n = int(DUR * SR)
    L = np.zeros(n, dtype=np.float64)
    R = np.zeros(n, dtype=np.float64)
    rng = np.random.default_rng(7)

    def add(buf, t, sig, amp=1.0, pan=0.0):
        i = int(t * SR)
        if i >= n: return
        m = min(len(sig), n - i)
        gl = amp * (1 - max(0.0, pan) * 0.6)
        gr = amp * (1 + min(0.0, pan) * 0.6)
        L[i:i + m] += sig[:m] * gl
        R[i:i + m] += sig[:m] * gr

    # chords: Am (A3 C4 E4), F (F3 A3 C4), C (C4 E4 G4), G (G3 B3 D4) -- MIDI
    chords = [(57, 60, 64), (53, 57, 60), (60, 64, 67), (55, 59, 62)]
    roots = [45, 41, 48, 43]
    bar = 4 * beat  # 4/4
    nb = int(DUR / bar) + 2
    for b in range(nb):
        b0 = b * bar
        ch = chords[b % 4]
        root = roots[b % 4]
        # arpeggio 8th notes: low-high-mid-high pattern, 2 octaves
        pat = [0, 1, 2, 1, 0, 1, 2, 1]
        for k in range(8):
            tt = b0 + k * eighth
            note = ch[pat[k]] + 12
            f = midi(note)
            d = 0.42
            t = np.arange(int(d * SR)) / SR
            env = np.exp(-t * 5.2)
            sig = (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t) + 0.12 * np.sin(2 * np.pi * 3 * f * t)) * env
            accent = 1.0 if k % 4 == 0 else 0.72
            add(None, tt, sig, 0.085 * accent, pan=-0.25 if k % 2 == 0 else 0.25)
        # bass root per beat (half-note thump each beat, root octave down)
        for k in range(4):
            tt = b0 + k * beat
            f = midi(root - 12)
            d = 0.40
            t = np.arange(int(d * SR)) / SR
            env = np.exp(-t * 6.0) * np.minimum(1, t / 0.012)
            sig = np.sin(2 * np.pi * f * t) * env
            add(None, tt, sig, 0.16, pan=0.0)
            # kick: freq 120 -> 42 Hz sweep
            dk = 0.26
            tk = np.arange(int(dk * SR)) / SR
            fk = 42 + (120 - 42) * np.exp(-tk * 28)
            phase = 2 * np.pi * np.cumsum(fk) / SR
            envk = np.exp(-tk * 11) * np.minimum(1, tk / 0.004)
            add(None, tt, np.sin(phase) * envk, 0.24, pan=0.0)
            # hi-hat on off-beat 8th
            th = tt + eighth
            dhh = 0.045
            thk = np.arange(int(dhh * SR)) / SR
            noise = rng.standard_normal(len(thk))
            hp = np.diff(noise, prepend=0)  # crude high-pass
            envh = np.exp(-thk * 70)
            add(None, th, hp * envh, 0.05, pan=0.15)
    # bus soft limit + fades
    mixL = np.tanh(L * 1.6) / 1.6
    mixR = np.tanh(R * 1.6) / 1.6
    fade_in = int(0.3 * SR)
    ramp_in = np.linspace(0, 1, fade_in)
    mixL[:fade_in] *= ramp_in; mixR[:fade_in] *= ramp_in
    fade_out = int(2.2 * SR)
    ramp_out = np.linspace(1, 0, fade_out) ** 1.5
    mixL[-fade_out:] *= ramp_out; mixR[-fade_out:] *= ramp_out
    # write wav 16-bit stereo
    out = os.path.join(AUDIO, "music.wav")
    data = np.stack([mixL, mixR], axis=1)
    data = np.clip(data, -1, 1)
    with wave.open(out, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((data * 32767).astype("<i2").tobytes())
    return out

def mix(voice, music):
    out = os.path.join(AUDIO, "mix.wav")
    fc = ("[0:a]volume=1.65[v];[1:a]volume=0.45[m];"
          "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.82:level=disabled[a]")
    run(["ffmpeg", "-y", "-i", voice, "-i", music, "-filter_complex", fc, "-map", "[a]",
         "-t", str(DUR), "-ar", str(SR), out])
    return out

if __name__ == "__main__":
    v = build_voice(); print("voice", v)
    m = synth_music(); print("music", m)
    x = mix(v, m); print("mix", x)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", x, "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "volume" in line: print(line.strip())