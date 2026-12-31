# -*- coding: UTF-8 -*-
"""Turn a pristine Steam Audio 4.7.0 source tree into the add-on's limited engine.

The add-on uses ten phonon functions: context create/release, HRTF create/release,
binaural effect create/apply/release, and audio-buffer allocate/free/interleave.
Everything else - scene geometry, ray tracing, probes, reflections, pathing, the
reverb effects, ambisonics, GPU backends - is dead weight for a screen reader and
drags in Intel IPP, oneMKL and Embree.

This script does the surgery deterministically:

  1. deletes the implementation files the ten functions never reach,
  2. writes ``api_stubs.cpp`` for the ``IContext`` virtuals whose implementations
     went away (they return ``IPL_STATUS_FAILURE`` / null, never crash),
  3. trims the C API definitions in ``phonon_interfaces.h`` so the export table
     shrinks too, and
  4. removes the deleted files from ``src/core/CMakeLists.txt`` and adds
     ``api_stubs.cpp`` to the same target - a generated file that is not
     compiled is the same as no file at all.

The accelerator backends need no edit: with IPP, oneMKL, Embree, Radeon Rays and
TrueAudioNext absent from ``deps/``, CMake disables them by itself, and PFFFT is
used for the FFT.

``--check`` prints the whole plan and verifies every assumption without writing.

Usage:
    python apply_patch.py /path/to/steam-audio --check
    python apply_patch.py /path/to/steam-audio
"""

import argparse
import json
import os
import re
import sys

UPSTREAM_VERSION = "project(Phonon VERSION 4.7.0)"

# Implementation files kept. This is the closure the ten functions need, proven to
# compile and run in the reference minimal build; the two panning files stay
# because the HRTF/panning headers reference them.
# Every entry earns its place: the file defines a symbol some kept file still
# references. A file that is merely "probably needed" does not belong here.
KEEP_CPP = (
    "api_audio_buffer.cpp",
    "api_binaural_effect.cpp",
    "api_context.cpp",
    "api_hrtf.cpp",
    "api_panning_effect.cpp",
    # hrtf_database.cpp reads AmbisonicsPanningEffect::kVirtualSpeakers, and this
    # file is the only definition of it. It needs sh.cpp and panning_effect.cpp,
    # both already kept.
    "ambisonics_panning_effect.cpp",
    "array_math.cpp",
    "audio_buffer.cpp",
    "bands.cpp",
    "binaural_effect.cpp",
    "context.cpp",
    "hrtf.cpp",
    "hrtf_database.cpp",
    "hrtf_map.cpp",
    "hrtf_map_factory.cpp",
    # AVX is on by default and --minimal does not clear it, so the root
    # CMakeLists defines IPL_ENABLE_FLOAT8 and iir.cpp dispatches to
    # IIR2Filterer::resetFilter_float8 / setFilter_float8 / apply_float8 and
    # IIRFilterer::applyFloat8_switchable / applyFloat8_iir2. This file is the
    # only definition of those five. Dropping it to save bytes would also drop
    # the spatial audio quality the engine exists for.
    "float8_iir.cpp",
    "iir.cpp",
    "library.cpp",
    "log.cpp",
    "math_functions.cpp",
    "memory_allocator.cpp",
    "null_profiler.cpp",
    "overlap_add_convolution_effect.cpp",
    "panning_effect.cpp",
    "pffft_fft.cpp",
    "profiler.cpp",
    "sampling.cpp",
    "serialized_object.cpp",
    "sh.cpp",
    "sofa_hrtf_map.cpp",
    "speaker_layout.cpp",
    "window_function.cpp",
    "pch.cpp",
)

# Written by this script; it must not be listed as an upstream file.
GENERATED_CPP = ("api_stubs.cpp",)

# The line in the core target's source list the generated file is added after.
# api_context.cpp is the file that would otherwise define these virtuals, so the
# stub file belongs next to it.
STUB_ANCHOR = "api_context.cpp"

# C API definitions kept in phonon_interfaces.h: the ten the wrapper imports plus
# their retain/reset/tail siblings, which cost nothing and protect a future shim.
# The ten functions steam_audio.dll imports from phonon.dll, read out of the
# shim's own import table. If one of them is not exported, Windows refuses to
# load the shim and the add-on loses its spatial audio, so this list is the
# requirement KEEP_EXPORTS has to cover. It is checked here and again on the
# built DLL by check_exports.py.
SHIM_IMPORTS = (
    "iplAudioBufferAllocate", "iplAudioBufferFree", "iplAudioBufferInterleave",
    "iplBinauralEffectApply", "iplBinauralEffectCreate", "iplBinauralEffectRelease",
    "iplContextCreate", "iplContextRelease", "iplHRTFCreate", "iplHRTFRelease",
)

KEEP_EXPORTS = (
    "iplContextCreate", "iplContextRetain", "iplContextRelease",
    "iplHRTFCreate", "iplHRTFRetain", "iplHRTFRelease",
    "iplBinauralEffectCreate", "iplBinauralEffectRetain", "iplBinauralEffectRelease",
    "iplBinauralEffectApply",
    "iplBinauralEffectReset", "iplBinauralEffectGetTailSize", "iplBinauralEffectGetTail",
    "iplAudioBufferAllocate", "iplAudioBufferFree", "iplAudioBufferInterleave",
    "iplAudioBufferDeinterleave", "iplAudioBufferMix", "iplAudioBufferDownmix",
    "iplAudioBufferConvertAmbisonics",
)

STUB_BODIES = {
    "IPLerror": "return IPL_STATUS_FAILURE;",
    "void": "",
    "IPLVector3": "IPLVector3 zero = { 0.0f, 0.0f, 0.0f };\n    return zero;",
    "bool": "return false;",
    "IPLint32": "return 0;",
    "IPLfloat32": "return 0.0f;",
}


class PatchError(Exception):
    """The source tree does not look like Steam Audio 4.7.0 any more."""


def read(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as handle:
        return handle.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(text)


def check_upstream(root):
    cmake = os.path.join(root, "core", "CMakeLists.txt")
    if not os.path.exists(cmake):
        raise PatchError("%s does not look like the Steam Audio source (no core/CMakeLists.txt)" % root)
    if UPSTREAM_VERSION not in read(cmake):
        raise PatchError("expected %r in core/CMakeLists.txt; this is not Steam Audio 4.7.0" % UPSTREAM_VERSION)


def plan_deletions(source_dir):
    present = sorted(name for name in os.listdir(source_dir) if name.endswith(".cpp"))
    keep = set(KEEP_CPP) | set(GENERATED_CPP)
    missing = sorted(set(KEEP_CPP) - set(present))
    if missing:
        raise PatchError("expected files are absent from %s: %s" % (source_dir, ", ".join(missing)))
    return sorted(name for name in present if name not in keep)


def parse_icontext_virtuals(header_text):
    """Return [(return_type, name, arguments)] for the pure virtuals of IContext."""
    start = header_text.find("class IContext\n{")
    if start < 0:
        raise PatchError("class IContext not found in phonon_interfaces.h")
    end = header_text.find("\n};", start)
    body = header_text[start:end]
    virtuals = []
    for match in re.finditer(r"virtual\s+(.+?)\s+(\w+)\s*\((.*?)\)\s*=\s*0;", body, re.S):
        return_type = " ".join(match.group(1).split())
        name = match.group(2)
        arguments = " ".join(match.group(3).split())
        virtuals.append((return_type, name, arguments))
    if len(virtuals) < 40:
        raise PatchError("only %d IContext virtuals parsed; the header layout changed" % len(virtuals))
    return virtuals


def implemented_virtuals(source_dir, keep_cpp):
    implemented = set()
    pattern = re.compile(r"CContext::(\w+)\s*\(")
    for name in keep_cpp:
        path = os.path.join(source_dir, name)
        if os.path.exists(path):
            implemented.update(pattern.findall(read(path)))
    return implemented


# ``iplContextCreate`` (kept) calls ``CContext::createContext``, and upstream
# defines that in api_validation_layer.cpp - the file the limited engine drops.
# The body below is upstream's, minus the validation branch, which needs the
# CValidatedContext class from that same file. A caller that asks for
# IPL_CONTEXTFLAGS_VALIDATION gets IPL_STATUS_FAILURE instead of a context that
# quietly skipped the checks it asked for; the add-on never sets that flag.
CONTEXT_CREATE = """// iplContextCreate() has no other definition left in the limited engine.
IPLerror CContext::createContext(IPLContextSettings* settings, IContext** context)
{
    if (!settings || !context)
        return IPL_STATUS_FAILURE;

    if (settings->flags & IPL_CONTEXTFLAGS_VALIDATION)
        return IPL_STATUS_FAILURE;

    if (!isVersionCompatible(settings->version))
        return IPL_STATUS_FAILURE;

    Context::sAPIVersion = settings->version;

    auto _allocateCallback = reinterpret_cast<AllocateCallback>(settings->allocateCallback);
    auto _freeCallback = reinterpret_cast<FreeCallback>(settings->freeCallback);
    Context::sMemory.init(_allocateCallback, _freeCallback);

    try
    {
        auto _context = reinterpret_cast<CContext*>(gMemory().allocate(sizeof(CContext), Memory::kDefaultAlignment));
        new (_context) CContext(settings);
        *context = _context;
    }
    catch (Exception exception)
    {
        return static_cast<IPLerror>(exception.status());
    }

    return IPL_STATUS_SUCCESS;
}
"""


def stub_source(virtuals, implemented):
    """Build api_stubs.cpp for the virtuals that no kept file implements."""
    lines = [
        "// Generated by scripts/steam-audio-limited/apply_patch.py - do not edit.",
        "//",
        "// The limited engine keeps only the context, HRTF, binaural and audio-buffer",
        "// code. Every other IContext virtual still has to exist for the interface to",
        "// link, so it is stubbed: a caller gets IPL_STATUS_FAILURE or a null handle",
        "// instead of a crash, and the add-on never calls these.",
        "",
        '#include "error.h"',
        '#include "context.h"',
        '#include "memory_allocator.h"',
        '#include "vector.h"',
        "using namespace ipl;",
        "",
        '#include "phonon.h"',
        "",
        "#define STEAMAUDIO_SKIP_API_FUNCTIONS",
        '#include "phonon_interfaces.h"',
        '#include "api_context.h"',
        "",
        "namespace api {",
        "",
    ]
    stubbed = []
    for return_type, name, arguments in virtuals:
        if name in implemented:
            continue
        body = STUB_BODIES.get(return_type)
        if body is None:
            if return_type.endswith("*"):
                body = "return nullptr;"
            else:
                raise PatchError("no stub rule for return type %r (virtual %s)" % (return_type, name))
        lines.append("%s CContext::%s(%s)" % (return_type, name, arguments))
        lines.append("{")
        if body:
            lines.append("    " + body)
        lines.append("}")
        lines.append("")
        stubbed.append(name)
    lines.append(CONTEXT_CREATE)
    lines.append("}")
    lines.append("")
    return "\n".join(lines), stubbed


def trim_exports(header_text, keep_exports):
    """Delete the C API definitions in phonon_interfaces.h that we do not ship."""
    removed = []
    result = []
    index = 0
    pattern = re.compile(r"^([A-Za-z_][\w\s\*]*?)\bIPLCALL\s+(ipl\w+)\s*\(", re.M)
    while True:
        match = pattern.search(header_text, index)
        if not match:
            result.append(header_text[index:])
            break
        name = match.group(2)
        result.append(header_text[index:match.start()])
        if name in keep_exports:
            result.append(match.group(0))
            index = match.end()
            continue
        # find the end of the function body by matching braces from the opening one
        brace = header_text.find("{", match.end())
        if brace < 0:
            raise PatchError("no body found for %s" % name)
        depth = 0
        cursor = brace
        while cursor < len(header_text):
            character = header_text[cursor]
            if character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
                if depth == 0:
                    break
            cursor += 1
        if depth != 0:
            raise PatchError("unbalanced braces after %s" % name)
        index = cursor + 1
        while index < len(header_text) and header_text[index] == "\n":
            index += 1
        removed.append(name)
    return "".join(result), removed


def edit_cmake(cmake_text, deleted):
    """Drop the deleted files from the core target's source list, add the stubs.

    A few files in the tree are not listed in CMakeLists.txt at all (dead sources
    upstream), so a missing line is not an error by itself. What must not survive
    is a reference to a file that no longer exists: that breaks the build later,
    in CMake, with a message that hides the real cause.

    ``api_stubs.cpp`` is written by this script, so upstream never lists it. It
    still has to be compiled: it is the only definition left for every
    ``CContext`` virtual whose backend file went away, and without a line here
    the link ends with one unresolved symbol per virtual, all of them pointing at
    ``api_context.obj`` - which looks like a missing implementation in a file
    that was never supposed to have one.
    """
    removed_lines = 0
    unlisted = []
    for name in deleted:
        pattern = re.compile(r"^[ \t]*%s[ \t]*\n" % re.escape(name), re.M)
        cmake_text, count = pattern.subn("", cmake_text)
        if count == 0:
            unlisted.append(name)
        removed_lines += count
    leftovers = [name for name in deleted if re.search(r"\b%s\b" % re.escape(name), cmake_text)]
    if leftovers:
        raise PatchError("still referenced by CMakeLists.txt: %s" % ", ".join(leftovers))
    if re.search(r"^[ \t]*%s[ \t]*\n" % re.escape(GENERATED_CPP[0]), cmake_text, re.M):
        raise PatchError("%s is already listed in CMakeLists.txt" % GENERATED_CPP[0])
    anchor = re.compile(r"^([ \t]*)%s[ \t]*\n" % re.escape(STUB_ANCHOR), re.M)
    match = anchor.search(cmake_text)
    if not match:
        raise PatchError("no %s line in CMakeLists.txt to add %s next to"
                         % (STUB_ANCHOR, GENERATED_CPP[0]))
    listed = match.group(0) + match.group(1) + GENERATED_CPP[0] + "\n"
    cmake_text = cmake_text[:match.start()] + listed + cmake_text[match.end():]
    if len(re.findall(r"^[ \t]*%s[ \t]*$" % re.escape(GENERATED_CPP[0]), cmake_text, re.M)) != 1:
        raise PatchError("%s was added more than once to CMakeLists.txt" % GENERATED_CPP[0])
    return cmake_text, removed_lines, unlisted


MYSOFA_CRT_FLAGS = (
    # libmysofa pins cmake_minimum_required(VERSION 3.5), so CMP0091 stays OLD
    # inside it: the CMAKE_MSVC_RUNTIME_LIBRARY that get_dependencies.py does
    # pass is silently ignored, and CMake falls back to the flag defaults - whose
    # Release set starts with /MD. mysofa.lib then imports the DLL runtime
    # (__imp_fopen, __imp_realloc, __imp___stdio_common_vsscanf ...) while
    # phonon links the static one, because STEAMAUDIO_STATIC_RUNTIME is ON
    # upstream, and the link dies on those eight symbols.
    #
    # Under the old policy the only lever is the flag set itself: replacing it
    # removes the /MD instead of shadowing it. A toolchain file with
    # CMAKE_POLICY_DEFAULT_CMP0091 cannot help, because cmake_minimum_required
    # sets the policy explicitly and that wins over any default.
    "-DCMAKE_C_FLAGS_RELEASE=/MT /O2 /Ob2 /DNDEBUG",
    "-DCMAKE_C_FLAGS_RELWITHDEBINFO=/MT /Zi /O2 /Ob1 /DNDEBUG",
    "-DCMAKE_C_FLAGS_MINSIZEREL=/MT /O1 /Ob1 /DNDEBUG",
    "-DCMAKE_CXX_FLAGS_RELEASE=/MT /O2 /Ob2 /DNDEBUG",
    "-DCMAKE_CXX_FLAGS_RELWITHDEBINFO=/MT /Zi /O2 /Ob1 /DNDEBUG",
    "-DCMAKE_CXX_FLAGS_MINSIZEREL=/MT /O1 /Ob1 /DNDEBUG",
)


def plan_dependencies(path):
    """Build libmysofa against the static CRT, the same one phonon uses.

    The whole engine links one CRT: STEAMAUDIO_STATIC_RUNTIME defaults to ON
    upstream, so phonon is compiled /MT and the published phonon.dll carries no
    dependency on the Visual C++ redistributable. mysofa is the one dependency
    that ignores the runtime-library variable (old policy), so it is the one
    that needs the flags spelled out; without them the build stops on
    ``mysofa.lib(reader.obj) : error LNK2001: unresolved external symbol
    __imp_fopen``.

    The flags are added as their own windows layer, so other platforms keep the
    dependency exactly as upstream ships it. Returns the new file text and the
    number of flags added; nothing is written here.
    """
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    original = json.loads(text)
    if "mysofa" not in original:
        raise PatchError("dependencies.json has no mysofa entry to patch")
    for layer in original["mysofa"].get("configure", {}).get("cmake", []):
        if any(flag.startswith("-DCMAKE_C_FLAGS_RELEASE=") for flag in layer.get("flags", [])):
            raise PatchError("mysofa already carries a CRT flag override in dependencies.json")
    # Insert the layer as text instead of re-serialising the file: the upstream
    # formatting is not json.dump's, and a build-time rewrite of 800 lines is
    # noise nobody wants to read in a diff. The result is parsed again below.
    start = text.find('\n    "mysofa": {')
    if start < 0:
        raise PatchError("dependencies.json has no mysofa entry to patch")
    marker = '"cmake": ['
    pos = text.find(marker, start)
    if pos < 0:
        raise PatchError("mysofa has no cmake layer list in dependencies.json")
    layer = (
        '\n                {\n'
        '                    "platforms": ["windows-x86", "windows-x64"],\n'
        '                    "flags": [\n'
        + ",\n".join('                        "%s"' % flag for flag in MYSOFA_CRT_FLAGS)
        + '\n                    ]\n'
        '                },'
    )
    patched = text[:pos + len(marker)] + layer + text[pos + len(marker):]
    check = json.loads(patched)
    layers = check["mysofa"]["configure"]["cmake"]
    if not layers or layers[0].get("flags") != list(MYSOFA_CRT_FLAGS):
        raise PatchError("the mysofa CRT layer did not land in mysofa's own layer list")
    return patched, len(MYSOFA_CRT_FLAGS)


def run(root, check_only):
    check_upstream(root)
    source_dir = os.path.join(root, "core", "src", "core")
    deleted = plan_deletions(source_dir)
    header_path = os.path.join(source_dir, "phonon_interfaces.h")
    header_text = read(header_path)
    virtuals = parse_icontext_virtuals(header_text)
    implemented = implemented_virtuals(source_dir, KEEP_CPP)
    stubs, stubbed = stub_source(virtuals, implemented)
    uncovered = [name for name in SHIM_IMPORTS if name not in KEEP_EXPORTS]
    if uncovered:
        raise PatchError(
            "KEEP_EXPORTS is missing function(s) the shim imports: %s" % ", ".join(uncovered)
        )
    trimmed, removed_exports = trim_exports(header_text, set(KEEP_EXPORTS))

    print("keep %d implementation files, delete %d" % (len(KEEP_CPP), len(deleted)))
    print("IContext virtuals: %d, implemented by kept files: %d, stubbed: %d"
          % (len(virtuals), len(virtuals) - len(stubbed), len(stubbed)))
    print("exports kept: %d, export definitions removed: %d" % (len(KEEP_EXPORTS), len(removed_exports)))
    missing = [name for name in KEEP_EXPORTS if name not in trimmed]
    if missing:
        raise PatchError("kept exports missing from the trimmed header: %s" % ", ".join(missing))
    cmake_path = os.path.join(source_dir, "CMakeLists.txt")
    cmake_text, removed_lines, unlisted = edit_cmake(read(cmake_path), deleted)
    print("CMake: %d source lines removed, %d files were not listed, %s added to the target"
          % (removed_lines, len(unlisted), GENERATED_CPP[0]))
    deps_path = os.path.join(root, "core", "build", "dependencies.json")
    deps_text, flags = plan_dependencies(deps_path)
    print("mysofa: %d static-CRT flags to add to core/build/dependencies.json" % flags)

    if check_only:
        print("deleted files:", ", ".join(deleted))
        print("not listed in CMake:", ", ".join(unlisted) or "none")
        print("stubbed virtuals:", ", ".join(stubbed))
        return 0

    # Write last, so a failure above leaves the tree untouched.
    write(cmake_path, cmake_text)
    for name in deleted:
        os.remove(os.path.join(source_dir, name))
    write(os.path.join(source_dir, "api_stubs.cpp"), stubs)
    write(header_path, trimmed)
    write(deps_path, deps_text)
    print("wrote api_stubs.cpp, trimmed phonon_interfaces.h, patched CMakeLists.txt, dependencies.json")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", help="path to the Steam Audio 4.7.0 source tree")
    parser.add_argument("--check", action="store_true", help="report the plan without changing anything")
    args = parser.parse_args(argv)
    try:
        return run(os.path.abspath(args.root), args.check)
    except PatchError as error:
        print("patch failed: %s" % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
