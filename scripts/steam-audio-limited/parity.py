# -*- coding: UTF-8 -*-
"""Compare the limited engine's audio against the engine users already have.

The gate is the sound, not the file size. This script drives ``steam_audio.dll``
- the shim the add-on loads - once with the published phonon.dll beside it and
once with the newly built one, feeds both the same signal, and compares the
samples they return. If the samples differ, the engine does not ship.

Two engines cannot share a process: the shim links against ``phonon.dll`` by
name, so the second load would bind to the copy the first one already pulled in.
Each engine therefore runs in its own child process, in its own directory, with
the shim copied next to it - which is also the only way to be sure which DLL the
shim actually bound to.

Thresholds, and why these numbers:

  * the outputs are 16-bit samples, so one step is one LSB, about -90 dBFS. A
    difference of one step on a handful of samples is below anything a person
    can hear.
  * a systematic change - a different HRTF, a different filter, a different
    interleave - moves every sample by far more than one step, so it fails on
    the fraction and on the correlation at once.
  * they are deliberately not relaxed to make a build pass. A failing parity
    means the limited engine sounds different, which is the one thing it must
    not do.

Usage:
    python parity.py --reference-dll published/phonon.dll \
        --candidate-dll build/phonon.dll --shim steam_audio.dll --json
"""

import argparse
import base64
import ctypes
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile

SAMPLE_RATE = 44100
FRAME_SIZE = 1024
# A whole number of frames: the shim is built for streaming, but a length that
# is not a multiple of the frame size would test its padding as much as the
# engine, and both engines would have to fail the same way for the run to pass.
DURATION_SAMPLES = FRAME_SIZE * 43
REVERB_SETTINGS = (0.6, 0.4, 0.3, 0.7, 1.0)

# name, horizontal angle, vertical angle. The set covers the directions a screen
# reader's audio takes: centre, either side, hard side, and off the horizontal.
CASES = (
    ("centre", 0.0, 0.0),
    ("right", 30.0, 0.0),
    ("left", -45.0, 15.0),
    ("hard_right", 90.0, 0.0),
    ("above", 0.0, 45.0),
)

MAX_ABS_DIFF = 1
MAX_DIFF_FRACTION = 0.001
MIN_CORRELATION = 0.9999
WORKER_TIMEOUT_SECONDS = 600


class ParityError(Exception):
    pass


def signal(count=DURATION_SAMPLES):
    """A fixed, repeatable test signal: two tones plus an impulse."""
    samples = []
    for i in range(count):
        value = 0.5 * math.sin(2.0 * math.pi * 440.0 * i / SAMPLE_RATE)
        value += 0.25 * math.sin(2.0 * math.pi * 1234.5 * i / SAMPLE_RATE)
        samples.append(value)
    if count > 100:
        samples[100] = 0.9
    return samples


def pcm16(count=DURATION_SAMPLES):
    """The same signal as 16-bit samples, for the reverb path."""
    return [max(-32768, min(32767, int(round(value * 32767)))) for value in signal(count)]


def run_engine(directory):
    """Load the shim in this directory and return every output as raw bytes."""
    shim = os.path.join(directory, "steam_audio.dll")
    if not os.path.exists(shim):
        raise ParityError("no steam_audio.dll in %s" % directory)
    dll = ctypes.CDLL(shim)

    dll.initialize_steam_audio.argtypes = [ctypes.c_int, ctypes.c_int]
    dll.initialize_steam_audio.restype = ctypes.c_bool
    dll.cleanup_steam_audio.argtypes = []
    dll.cleanup_steam_audio.restype = None
    dll.set_reverb_settings.argtypes = [ctypes.c_float] * 5
    dll.set_reverb_settings.restype = ctypes.c_bool
    dll.process_sound.argtypes = [
        ctypes.POINTER(ctypes.c_float),
        ctypes.c_int,
        ctypes.c_float,
        ctypes.c_float,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_int16)),
        ctypes.POINTER(ctypes.c_int),
    ]
    dll.process_sound.restype = ctypes.c_bool
    dll.apply_reverb.argtypes = [
        ctypes.POINTER(ctypes.c_int16),
        ctypes.c_int,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_int16)),
        ctypes.POINTER(ctypes.c_int),
    ]
    dll.apply_reverb.restype = ctypes.c_bool
    dll.free_output_sound.argtypes = [ctypes.POINTER(ctypes.c_int16)]
    dll.free_output_sound.restype = None

    if not dll.initialize_steam_audio(SAMPLE_RATE, FRAME_SIZE):
        raise ParityError("initialize_steam_audio(%d, %d) returned false"
                          % (SAMPLE_RATE, FRAME_SIZE))

    outputs = {}
    try:
        mono = signal()
        length = len(mono)
        floats = (ctypes.c_float * length)(*mono)
        for name, angle_x, angle_y in CASES:
            out_ptr = ctypes.POINTER(ctypes.c_int16)()
            out_len = ctypes.c_int()
            ok = dll.process_sound(floats, length, ctypes.c_float(angle_x),
                                   ctypes.c_float(angle_y), ctypes.byref(out_ptr),
                                   ctypes.byref(out_len))
            if not ok or not out_ptr:
                raise ParityError("process_sound failed for the %s case" % name)
            try:
                outputs[name] = ctypes.string_at(out_ptr, out_len.value * 2)
            finally:
                dll.free_output_sound(out_ptr)

        if not dll.set_reverb_settings(*[ctypes.c_float(v) for v in REVERB_SETTINGS]):
            raise ParityError("set_reverb_settings returned false")
        pcm = pcm16()
        pcm_length = len(pcm)
        shorts = (ctypes.c_int16 * pcm_length)(*pcm)
        out_ptr = ctypes.POINTER(ctypes.c_int16)()
        out_len = ctypes.c_int()
        ok = dll.apply_reverb(shorts, pcm_length, ctypes.byref(out_ptr), ctypes.byref(out_len))
        if not ok or not out_ptr:
            raise ParityError("apply_reverb failed")
        try:
            outputs["reverb"] = ctypes.string_at(out_ptr, out_len.value * 2)
        finally:
            dll.free_output_sound(out_ptr)
    finally:
        dll.cleanup_steam_audio()
    return outputs


def worker(directory, out_path):
    try:
        outputs = run_engine(directory)
    except (ParityError, OSError) as error:
        report = {"ok": False, "error": str(error)}
    else:
        report = {
            "ok": True,
            "cases": {name: base64.b64encode(blob).decode("ascii")
                      for name, blob in outputs.items()},
        }
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle)


def samples_of(blob):
    return list(struct.unpack("<%dh" % (len(blob) // 2), blob))


def compare(reference, candidate):
    """Compare two 16-bit sample lists. Returns a report dict for one case."""
    if len(reference) != len(candidate):
        return {"ok": False, "problem": "the engines returned %d and %d samples"
                % (len(reference), len(candidate))}
    if not reference:
        return {"ok": False, "problem": "both engines returned no samples"}
    peak = max(abs(value) for value in reference)
    if peak == 0:
        return {"ok": False, "problem": "the reference engine returned silence, so the comparison proves nothing"}

    differences = [abs(a - b) for a, b in zip(reference, candidate)]
    max_diff = max(differences)
    differing = sum(1 for value in differences if value > MAX_ABS_DIFF)
    fraction = differing / float(len(reference))
    rms = math.sqrt(sum(value * value for value in differences) / float(len(differences)))

    mean_ref = sum(reference) / float(len(reference))
    mean_cand = sum(candidate) / float(len(candidate))
    cov = sum((a - mean_ref) * (b - mean_cand) for a, b in zip(reference, candidate))
    var_ref = sum((a - mean_ref) ** 2 for a in reference)
    var_cand = sum((b - mean_cand) ** 2 for b in candidate)
    correlation = cov / math.sqrt(var_ref * var_cand) if var_ref and var_cand else 0.0

    problems = []
    if max_diff > MAX_ABS_DIFF:
        problems.append("max difference %d is above %d" % (max_diff, MAX_ABS_DIFF))
    if fraction > MAX_DIFF_FRACTION:
        problems.append("%d of %d samples differ by more than %d (%.3f%%, allowed %.3f%%)"
                        % (differing, len(reference), MAX_ABS_DIFF, fraction * 100,
                           MAX_DIFF_FRACTION * 100))
    if correlation < MIN_CORRELATION:
        problems.append("correlation %.6f is below %.6f" % (correlation, MIN_CORRELATION))
    return {
        "ok": not problems,
        "samples": len(reference),
        "peak": peak,
        "max_abs_diff": max_diff,
        "differing": differing,
        "differing_fraction": round(fraction, 6),
        "rms_diff": round(rms, 4),
        "correlation": round(correlation, 8),
        "problems": problems,
    }


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference-dll", help="the phonon.dll users already have")
    parser.add_argument("--candidate-dll", help="the phonon.dll that was just built")
    parser.add_argument("--shim", help="steam_audio.dll from the add-on")
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--dir", help=argparse.SUPPRESS)
    parser.add_argument("--out", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.worker:
        worker(args.dir, args.out)
        return 0

    if not (args.reference_dll and args.candidate_dll and args.shim):
        parser.error("--reference-dll, --candidate-dll and --shim are all required")

    report = {"reference": args.reference_dll, "candidate": args.candidate_dll}
    for label, path in (("reference", args.reference_dll), ("candidate", args.candidate_dll)):
        if not os.path.exists(path):
            print("parity failed: no %s engine at %s" % (label, path), file=sys.stderr)
            return 2

    reference_hash = sha256_of(args.reference_dll)
    candidate_hash = sha256_of(args.candidate_dll)
    report["reference_sha256"] = reference_hash
    report["candidate_sha256"] = candidate_hash
    if reference_hash == candidate_hash:
        print("parity failed: both paths hold the same engine (%s), so there is nothing to compare"
              % reference_hash, file=sys.stderr)
        return 2

    workdir = tempfile.mkdtemp(prefix="phonon-parity-")
    results = {}
    try:
        for label, engine in (("reference", args.reference_dll), ("candidate", args.candidate_dll)):
            directory = os.path.join(workdir, label)
            os.makedirs(directory)
            shutil.copy2(args.shim, os.path.join(directory, "steam_audio.dll"))
            shutil.copy2(engine, os.path.join(directory, "phonon.dll"))
            out_path = os.path.join(directory, "result.json")
            command = [sys.executable, os.path.abspath(__file__), "--worker",
                       "--dir", directory, "--out", out_path]
            completed = subprocess.run(command, capture_output=True, text=True,
                                       timeout=WORKER_TIMEOUT_SECONDS)
            if completed.returncode != 0 or not os.path.exists(out_path):
                print("parity failed: the %s engine could not be driven (%s)%s"
                      % (label, completed.returncode,
                         (": " + completed.stderr.strip()) if completed.stderr.strip() else ""),
                      file=sys.stderr)
                return 2
            with open(out_path, encoding="utf-8") as handle:
                results[label] = json.load(handle)
            if not results[label].get("ok"):
                print("parity failed: the %s engine could not be driven: %s"
                      % (label, results[label].get("error")), file=sys.stderr)
                return 2
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    cases = {}
    problems = []
    for name in [case[0] for case in CASES] + ["reverb"]:
        if name not in results["reference"]["cases"] or name not in results["candidate"]["cases"]:
            problems.append("the %s case is missing from one of the engines" % name)
            continue
        reference = samples_of(base64.b64decode(results["reference"]["cases"][name]))
        candidate = samples_of(base64.b64decode(results["candidate"]["cases"][name]))
        cases[name] = compare(reference, candidate)
        problems += ["%s: %s" % (name, problem) for problem in cases[name].get("problems", [])]
        if cases[name].get("problem"):
            problems.append("%s: %s" % (name, cases[name]["problem"]))

    report["cases"] = cases
    report["ok"] = not problems
    report["problems"] = problems

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for name, case in cases.items():
            if case.get("problem"):
                print("%-12s %s" % (name, case["problem"]))
                continue
            print("%-12s %d samples, max diff %d, %d differing, correlation %.6f"
                  % (name, case["samples"], case["max_abs_diff"], case["differing"],
                     case["correlation"]))
        print("parity: %s" % ("passed" if not problems else "FAILED"))
    if problems:
        for problem in problems:
            print("parity: %s" % problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
