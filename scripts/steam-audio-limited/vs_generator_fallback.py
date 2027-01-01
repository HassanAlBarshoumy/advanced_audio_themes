# -*- coding: UTF-8 -*-
"""Shelf patch: let Steam Audio's build scripts use the Visual Studio that is installed.

Steam Audio 4.7.0 hardcodes the CMake generator: ``get_dependencies.py:52`` and
``build.py:63`` map ``--toolchain vs2022`` to the literal string
``"Visual Studio 17 2022"``.  On a runner that only has a newer Visual Studio the
generator does not exist, so every dependency (and then the engine itself) fails
to configure.

This script rewrites both functions to return the generator CMake actually
offers, detected on the machine that runs it:

  * it asks ``cmake --help`` for the ``Visual Studio <major> <year>`` generators,
    takes the newest one, and confirms it with ``cmake -G <name> --system-information``;
  * it replaces the two functions with a constant return, after asserting that the
    upstream text is exactly what it expects (any drift is a hard error, so a new
    Steam Audio tag cannot silently produce a wrong patch);
  * it prints and stores the chosen generator, so a build artifact can say which
    toolchain produced it.

It is deliberately NOT part of build-phonon-limited.yml: that workflow pins
``windows-2022`` and needs no patch. Adopt this only if that image stops working.

To adopt, two edits, and the second one is not optional:

1. add a step after the engine patch and before the dependencies::

       - name: Use the installed Visual Studio generator
         shell: pwsh
         run: |
           python scripts/steam-audio-limited/vs_generator_fallback.py "$env:RUNNER_TEMP\\steam-audio" `
             | Tee-Object -FilePath "$env:RUNNER_TEMP\\vs-generator.log"

2. make the workflow record the generator that was really used, not the one it
   hoped for. In the "Record the toolchain" step, replace::

       generator_used   = "$env:VS_GENERATOR"

   with::

       generator_used   = (Get-Content "$env:RUNNER_TEMP\\steam-audio\\core\\build\\vs-generator.txt" -ErrorAction SilentlyContinue)

   and read the guard's expected value from the same file, so build-info.json, the
   job summary and the artifact all name the generator the engine was built with.
   Without this, build-info.json keeps claiming "Visual Studio 17 2022" while the
   build used something else.

Usage:
    python vs_generator_fallback.py /path/to/steam-audio --dry-run
    python vs_generator_fallback.py /path/to/steam-audio
    python vs_generator_fallback.py /path/to/steam-audio --generator "Visual Studio 18 2026"
"""

import argparse
import os
import re
import subprocess
import sys

DEPS_SCRIPT = os.path.join("core", "build", "get_dependencies.py")
BUILD_SCRIPT = os.path.join("core", "build", "build.py")

# Exact upstream text. A mismatch means the tag changed and this patch has to be
# re-derived, never guessed at.
DEPS_ANCHOR = """def vs_generator_name(version):
    if version == 2013:
        return 'Visual Studio 12 2013'
    elif version == 2015:
        return 'Visual Studio 14 2015'
    elif version == 2017:
        return 'Visual Studio 15 2017'
    elif version == 2019:
        return 'Visual Studio 16 2019'
    elif version == 2022:
        return 'Visual Studio 17 2022'
    else:
        return 'unknown'
"""

BUILD_ANCHOR = """def generator_name(args):
    if args.platform == 'windows':
        suffix = ''
        generator = ''
        if args.toolchain == 'vs2013':
            generator = 'Visual Studio 12 2013'
        elif args.toolchain == 'vs2015':
            generator = 'Visual Studio 14 2015'
        elif args.toolchain == 'vs2017':
            generator = 'Visual Studio 15 2017'
        elif args.toolchain == 'vs2019':
            generator = 'Visual Studio 16 2019'
        elif args.toolchain == 'vs2022':
            generator = 'Visual Studio 17 2022'
        return generator + suffix
"""


class PatchError(Exception):
    """The tree does not look like Steam Audio 4.7.0, or no usable generator exists."""


def read(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as handle:
        return handle.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(text)


def cmake_generators():
    """Every Visual Studio generator the local CMake offers, newest first."""
    try:
        output = subprocess.run(["cmake", "--help"], capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise PatchError("could not run cmake --help: %s" % error) from error
    found = []
    for match in re.finditer(r"Visual Studio (\d+) (\d{4})", output):
        found.append((int(match.group(1)), int(match.group(2)), match.group(0)))
    found.sort(reverse=True)
    return [name for _major, _year, name in found]


def confirm(generator):
    """Ask CMake whether the generator really works here."""
    try:
        completed = subprocess.run(["cmake", "-G", generator, "--system-information"],
                                   capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as error:
        raise PatchError("could not test generator %r: %s" % (generator, error)) from error
    if completed.returncode != 0:
        raise PatchError(
            "generator %r is not usable here (cmake exited %d). Generators CMake lists: %s"
            % (generator, completed.returncode, ", ".join(cmake_generators()) or "none")
        )
    return True


def choose_generator(requested):
    if requested and requested != "auto":
        confirm(requested)
        return requested
    available = cmake_generators()
    if not available:
        raise PatchError("this CMake offers no Visual Studio generator; use the Ninja plan instead")
    confirm(available[0])
    return available[0]


def patched_deps_function(generator):
    return (
        "# Patched by scripts/steam-audio-limited/vs_generator_fallback.py.\n"
        "# Upstream hardcodes the Visual Studio 2022 generator, which does not exist on\n"
        "# every build image. This returns the generator CMake was confirmed to offer.\n"
        "VS_GENERATOR = %r\n"
        "\n"
        "\n"
        "def vs_generator_name(version):\n"
        "    return VS_GENERATOR\n" % generator
    )


def patched_build_function(generator):
    return (
        "# Patched by scripts/steam-audio-limited/vs_generator_fallback.py.\n"
        "# Upstream hardcodes the Visual Studio 2022 generator, which does not exist on\n"
        "# every build image. This returns the generator CMake was confirmed to offer.\n"
        "VS_GENERATOR = %r\n"
        "\n"
        "\n"
        "def generator_name(args):\n"
        "    if args.platform == 'windows':\n"
        "        return VS_GENERATOR\n"
        % generator
    )


def run(root, generator_name, dry_run):
    deps_path = os.path.join(root, DEPS_SCRIPT)
    build_path = os.path.join(root, BUILD_SCRIPT)
    for path in (deps_path, build_path):
        if not os.path.exists(path):
            raise PatchError("%s is missing; this is not a Steam Audio source tree" % path)

    deps_text = read(deps_path)
    build_text = read(build_path)
    if DEPS_ANCHOR not in deps_text:
        raise PatchError("get_dependencies.py does not contain the expected vs_generator_name(); "
                         "re-derive this patch for the new tag")
    if BUILD_ANCHOR not in build_text:
        raise PatchError("build.py does not contain the expected generator_name(); "
                         "re-derive this patch for the new tag")

    generator = choose_generator(generator_name)
    print("STEAM_AUDIO_VS_GENERATOR=%s" % generator)
    print("cmake generators available: %s" % (", ".join(cmake_generators()) or "none"))
    if dry_run:
        print("dry run: would patch %s and %s" % (DEPS_SCRIPT, BUILD_SCRIPT))
        return 0

    write(deps_path, deps_text.replace(DEPS_ANCHOR, patched_deps_function(generator), 1))
    write(build_path, build_text.replace(BUILD_ANCHOR, patched_build_function(generator), 1))
    # Record it next to the build so an artifact can say what produced it.
    # The workflow must read this file for build-info.json (see the adoption notes
    # at the top of this module): a hardcoded name in the workflow would keep
    # claiming the generator it expected instead of the one that was used.
    marker = os.path.join(root, "core", "build", "vs-generator.txt")
    write(marker, generator + "\n")
    print("patched both build scripts; wrote %s" % marker)
    print("adoption reminder: build-info.json must read generator_used from %s" % marker)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", help="path to the Steam Audio source tree")
    parser.add_argument("--generator", default="auto",
                        help='CMake generator to use, or "auto" to take the newest Visual Studio one')
    parser.add_argument("--dry-run", action="store_true", help="detect and report without writing")
    args = parser.parse_args(argv)
    try:
        return run(os.path.abspath(args.root), args.generator, args.dry_run)
    except PatchError as error:
        print("fallback patch failed: %s" % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
