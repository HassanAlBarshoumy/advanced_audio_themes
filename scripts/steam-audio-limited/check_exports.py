# -*- coding: UTF-8 -*-
"""Check a built phonon.dll against the functions the add-on actually needs.

The limited engine keeps ten of Steam Audio's C functions. That is not a style
choice: ``steam_audio.dll`` - the shim the add-on loads, and the only thing that
talks to phonon - imports exactly ten of them. If one is missing from the built
DLL's export table, Windows refuses to load the shim, and the add-on loses its
spatial audio. So the load-bearing check here is that every function the shim
imports is exported.

Two more things are worth failing on:

  * a forbidden export, ``iplSceneCreate`` by default. It is the scene/ray-trace
    half of Steam Audio, and the whole point of this build is that it is gone.
    Seeing it exported means the trim did not happen.
  * the export count. It is a signal rather than a guard - the shim's imports are
    what decide whether the add-on works - but a count that is not the expected
    one means the export table changed, and that deserves a look before shipping.

The export and import tables are read straight out of the PE file, so this runs
with the standard library alone and no dumpbin on PATH.

Usage:
    python check_exports.py path/to/phonon.dll --shim path/to/steam_audio.dll \
        --forbid iplSceneCreate --expect-exports 19 --json
"""

import argparse
import json
import struct
import sys


class CheckError(Exception):
    pass


def read_pe_tables(path):
    """Return (exports, ordinal_only_exports, {dll: [imported names]}) for a PE file."""
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:2] != b"MZ":
        raise CheckError("%s is not a PE file: no MZ header" % path)
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise CheckError("%s is not a PE file: no PE signature" % path)
    coff = pe + 4
    nsections, = struct.unpack_from("<H", data, coff + 2)
    optional_size, = struct.unpack_from("<H", data, coff + 16)
    optional = coff + 20
    magic, = struct.unpack_from("<H", data, optional)
    if magic not in (0x10B, 0x20B):
        raise CheckError("%s has an unknown optional header magic %#x" % (path, magic))
    wide = magic == 0x20B
    directories = optional + (112 if wide else 96)
    nrva, = struct.unpack_from("<I", data, directories - 4)
    dirs = [struct.unpack_from("<II", data, directories + 8 * i) for i in range(min(nrva, 16))]

    sections = []
    for i in range(nsections):
        offset = optional + optional_size + 40 * i
        virtual_size, virtual_address, raw_size, raw_address = struct.unpack_from(
            "<IIII", data, offset + 8)
        sections.append((virtual_address, max(virtual_size, raw_size), raw_address))

    def to_offset(rva):
        for virtual_address, size, raw_address in sections:
            if virtual_address <= rva < virtual_address + size:
                return raw_address + (rva - virtual_address)
        raise CheckError("%s: rva %#x is outside every section" % (path, rva))

    def to_string(rva):
        offset = to_offset(rva)
        return data[offset:data.index(b"\0", offset)].decode("ascii", "replace")

    exports = []
    ordinal_only = 0
    export_rva = dirs[0][0] if dirs else 0
    if export_rva:
        offset = to_offset(export_rva)
        (_, _, _, _, _, _, nfunctions, nnames, _, names_rva, ordinals_rva) = struct.unpack_from(
            "<IIHHIIIIIII", data, offset)
        for i in range(nnames):
            name_rva, = struct.unpack_from("<I", data, to_offset(names_rva) + 4 * i)
            exports.append(to_string(name_rva))
        ordinal_only = nfunctions - nnames

    imports = {}
    import_rva = dirs[1][0] if len(dirs) > 1 else 0
    if import_rva:
        offset = to_offset(import_rva)
        while True:
            original_thunk, _, _, name_rva, first_thunk = struct.unpack_from(
                "<IIIII", data, offset)
            if name_rva == 0 and first_thunk == 0 and original_thunk == 0:
                break
            dll = to_string(name_rva).lower()
            names = []
            step, ordinal_flag = (8, 1 << 63) if wide else (4, 1 << 31)
            fmt = "<Q" if wide else "<I"
            entry = original_thunk or first_thunk
            while True:
                value, = struct.unpack_from(fmt, data, to_offset(entry))
                if value == 0:
                    break
                if not value & ordinal_flag:
                    # The thunk points at IMAGE_IMPORT_BY_NAME: a two byte hint
                    # followed by the name.
                    names.append(to_string((value & 0x7FFFFFFF) + 2))
                entry += step
            imports[dll] = names
            offset += 20
    return exports, ordinal_only, imports


def audit(exports, imports, forbidden, expected_exports):
    """Return the list of problems. An empty list means the DLL may ship."""
    exported = set(exports)
    problems = []

    wanted = sorted(set(imports))
    missing = [name for name in wanted if name not in exported]
    if missing:
        problems.append(
            "the shim imports %d function(s) this engine does not export: %s"
            % (len(missing), ", ".join(missing)))

    present_forbidden = [name for name in forbidden if name in exported]
    if present_forbidden:
        problems.append(
            "forbidden export(s) still present, so the trim did not happen: %s"
            % ", ".join(present_forbidden))

    if expected_exports is not None and len(exports) != expected_exports:
        problems.append(
            "the engine exports %d function(s), %d expected"
            % (len(exports), expected_exports))
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dll", help="the phonon.dll that was just built")
    parser.add_argument("--shim", required=True,
                        help="steam_audio.dll from the add-on; its phonon imports are the requirement")
    parser.add_argument("--forbid", action="append", default=[],
                        help="an export that must not be present; repeatable")
    parser.add_argument("--expect-exports", type=int, default=None,
                        help="the number of exports the build should produce")
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    args = parser.parse_args(argv)

    try:
        exports, ordinal_only, _ = read_pe_tables(args.dll)
        _, _, shim_imports = read_pe_tables(args.shim)
    except (CheckError, OSError) as error:
        print("export check failed: %s" % error, file=sys.stderr)
        return 2

    wanted = [name for dll, names in shim_imports.items() if dll.endswith("phonon.dll")
              for name in names]
    if not wanted:
        print("export check failed: %s imports nothing from phonon.dll, so it is not the shim"
              % args.shim, file=sys.stderr)
        return 2

    problems = audit(exports, wanted, args.forbid, args.expect_exports)
    report = {
        "dll": args.dll,
        "shim": args.shim,
        "exports": len(exports),
        "ordinal_only_exports": ordinal_only,
        "expected_exports": args.expect_exports,
        "shim_imports": len(wanted),
        "forbidden": args.forbid,
        "ok": not problems,
        "problems": problems,
        "exported": sorted(exports),
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("%s: %d exports (%d ordinal only), the shim imports %d"
              % (args.dll, len(exports), ordinal_only, len(wanted)))
        for problem in problems:
            print("problem: %s" % problem)
        print("ok" if not problems else "FAILED")
    if problems:
        for problem in problems:
            print("export check: %s" % problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
