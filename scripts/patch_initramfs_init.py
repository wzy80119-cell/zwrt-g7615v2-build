#!/usr/bin/env python3
"""Replace /init inside a FIT (itb) initramfs so it does not copy the whole
rootfs into a tmpfs (which OOMs 512 MiB boards), then refresh the FIT hashes.

Parses the flattened device tree, finds the image node whose `type` is
"ramdisk", patches the cpio entry `init`, recompresses with the same method
(detected by magic), updates crc32/sha1/sha256 hash subnodes and serializes
the whole FIT again. Pure Python stdlib.

usage: patch_initramfs_init.py [--init-file PATH] <in.itb> <out.itb>
"""
import argparse
import gzip
import hashlib
import lzma
import struct
import sys
import zlib

FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE = 1
FDT_END_NODE = 2
FDT_PROP = 3
FDT_NOP = 4
FDT_END = 9

NEW_INIT = (
    b"#!/bin/sh\n"
    b"# Copyright (C) 2006 OpenWrt.org\n"
    b"export INITRAMFS=1\n"
    b"\n"
    b"exec /sbin/init\n"
)


def _pad4(n):
    return (n + 3) & ~3


class Node:
    def __init__(self, name):
        self.name = name
        self.props = []      # list of [name, value]
        self.children = []

    def get(self, name, default=None):
        for n, v in self.props:
            if n == name:
                return v
        return default

    def set(self, name, value):
        for p in self.props:
            if p[0] == name:
                p[1] = value
                return True
        return False


def parse_fdt(blob):
    (magic, totalsize, off_struct, off_strings, off_rsvmap,
     version, last_comp, boot_cpuid, size_strings, size_struct) = \
        struct.unpack(">10I", blob[:40])
    if magic != FDT_MAGIC:
        raise ValueError("bad FDT magic 0x%08x" % magic)
    if totalsize != len(blob):
        raise ValueError("FDT totalsize %d != file len %d" % (totalsize, len(blob)))
    if off_struct + size_struct > len(blob) or off_strings + size_strings > len(blob):
        raise ValueError("FDT header offsets out of range")
    strings = blob[off_strings:off_strings + size_strings]

    def prop_name(off):
        end = strings.find(b"\0", off)
        if end < 0:
            raise ValueError("unterminated FDT string at %d" % off)
        return strings[off:end].decode("latin1")

    pos = off_struct
    end = off_struct + size_struct
    stack = []
    root = None
    while pos < end:
        (tok,) = struct.unpack(">I", blob[pos:pos + 4])
        pos += 4
        if tok == FDT_BEGIN_NODE:
            nul = blob.find(b"\0", pos)
            if nul < 0:
                raise ValueError("unterminated node name")
            node = Node(blob[pos:nul].decode("latin1"))
            pos = _pad4(nul + 1)
            if stack:
                stack[-1].children.append(node)
            else:
                root = node
            stack.append(node)
        elif tok == FDT_END_NODE:
            if not stack:
                raise ValueError("unbalanced FDT_END_NODE")
            stack.pop()
        elif tok == FDT_PROP:
            length, nameoff = struct.unpack(">II", blob[pos:pos + 8])
            pos += 8
            value = blob[pos:pos + length]
            pos = _pad4(pos + length)
            if not stack:
                raise ValueError("FDT_PROP outside node")
            stack[-1].props.append([prop_name(nameoff), value])
        elif tok == FDT_NOP:
            continue
        elif tok == FDT_END:
            break
        else:
            raise ValueError("bad FDT token %d at %d" % (tok, pos - 4))
    if root is None or stack:
        raise ValueError("malformed FDT tree")
    meta = {
        "version": version,
        "last_comp": last_comp,
        "boot_cpuid": boot_cpuid,
        "rsvmap": blob[off_rsvmap:off_struct],
    }
    return root, meta


def serialize_fdt(root, meta):
    name_off = {}
    strings = bytearray()

    def nameoff(name):
        if name not in name_off:
            name_off[name] = len(strings)
            strings.extend(name.encode("latin1") + b"\0")
        return name_off[name]

    out = bytearray()

    def emit(node):
        out.extend(struct.pack(">I", FDT_BEGIN_NODE))
        out.extend(node.name.encode("latin1") + b"\0")
        out.extend(b"\0" * (_pad4(len(out)) - len(out)))
        for name, value in node.props:
            out.extend(struct.pack(">III", FDT_PROP, len(value), nameoff(name)))
            out.extend(value)
            out.extend(b"\0" * (_pad4(len(out)) - len(out)))
        for child in node.children:
            emit(child)
        out.extend(struct.pack(">I", FDT_END_NODE))

    emit(root)
    out.extend(struct.pack(">I", FDT_END))

    rsv = meta["rsvmap"]
    off_struct = 40 + len(rsv)
    off_strings = off_struct + len(out)
    totalsize = off_strings + len(strings)
    header = struct.pack(
        ">10I", FDT_MAGIC, totalsize, off_struct, off_strings, 40,
        meta["version"], meta["last_comp"], meta["boot_cpuid"],
        len(strings), len(out),
    )
    return bytes(header + rsv + bytes(out) + bytes(strings))


def find_node(node, pred, path=""):
    here = path + "/" + node.name
    if pred(node):
        return node, here
    for child in node.children:
        found = find_node(child, pred, here)
        if found:
            return found
    return None


def getprop_str(node, name):
    value = node.get(name)
    if value is None:
        return None
    return value.rstrip(b"\0").decode("latin1")


def parse_cpio(buf):
    pos = 0
    entries = []
    while True:
        hdr = buf[pos:pos + 110]
        magic = hdr[:6]
        if magic not in (b"070701", b"070702"):
            raise ValueError("bad cpio magic %r at %d" % (magic, pos))
        fields = [int(hdr[6 + i * 8:6 + (i + 1) * 8], 16) for i in range(13)]
        filesize, namesize = fields[6], fields[11]
        name = buf[pos + 110:pos + 110 + namesize - 1]
        dataoff = _pad4(pos + 110 + namesize)
        data = buf[dataoff:dataoff + filesize]
        entries.append((magic, fields, name, data))
        pos = _pad4(dataoff + filesize)
        if name == b"TRAILER!!!":
            break
    return entries, buf[pos:]


def build_cpio(entries, tail):
    out = bytearray()
    for magic, fields, name, data in entries:
        fields = list(fields)
        fields[6] = len(data)
        if magic == b"070702":
            fields[12] = sum(data) & 0xFFFFFFFF
        out.extend(magic)
        for value in fields:
            out.extend(b"%08X" % value)
        out.extend(name + b"\0")
        out.extend(b"\0" * (_pad4(len(out)) - len(out)))
        out.extend(data)
        out.extend(b"\0" * (_pad4(len(out)) - len(out)))
    out.extend(tail)
    return bytes(out)


def decompress_ramdisk(data):
    if data[:6] == b"\xfd7zXZ\x00":
        return "xz", lzma.decompress(data)
    if data[:2] == b"\x1f\x8b":
        return "gzip", gzip.decompress(data)
    if data[:6] in (b"070701", b"070702"):
        return "none", data
    raise ValueError("unknown ramdisk compression magic %s" % data[:8].hex())


def compress_ramdisk(kind, payload):
    if kind == "xz":
        return lzma.compress(payload, format=lzma.FORMAT_XZ,
                             check=lzma.CHECK_CRC32, preset=9)
    if kind == "gzip":
        return gzip.compress(payload, compresslevel=9, mtime=0)
    if kind == "none":
        return payload
    raise ValueError("unsupported compression %s" % kind)


def fit_digest(algorithm, data):
    algorithm = algorithm.strip().lower()
    if algorithm == "crc32":
        return struct.pack(">I", zlib.crc32(data) & 0xFFFFFFFF)
    if algorithm in ("sha1", "sha256", "sha512", "md5", "sha384"):
        return hashlib.new(algorithm, data).digest()
    raise ValueError("unsupported hash algorithm %r" % algorithm)


def patch_fit(blob, new_init):
    root, meta = parse_fdt(blob)
    found = find_node(
        root,
        lambda n: getprop_str(n, "type") == "ramdisk",
    )
    if not found:
        raise ValueError("no FIT image node with type=ramdisk")
    rd, rd_path = found
    if rd.get("data-position") is not None or rd.get("data-offset") is not None:
        raise ValueError("ramdisk uses external data-position/data-offset; unsupported")
    data = rd.get("data")
    if data is None:
        raise ValueError("ramdisk node has no data property")

    kind, cpio = decompress_ramdisk(data)
    entries, tail = parse_cpio(cpio)
    replaced = 0
    for i, (magic, fields, name, content) in enumerate(entries):
        if name in (b"init", b"./init"):
            entries[i] = (magic, fields, name, new_init)
            replaced += 1
    if replaced != 1:
        raise ValueError("expected exactly one init cpio entry, found %d" % replaced)
    new_cpio = build_cpio(entries, tail)
    new_data = compress_ramdisk(kind, new_cpio)

    rd.set("data", new_data)
    rd.set("size", struct.pack(">I", len(new_data)))
    for child in rd.children:
        algo = getprop_str(child, "algo")
        if algo and child.get("value") is not None:
            child.set("value", fit_digest(algo, new_data))

    out = serialize_fdt(root, meta)
    verify_fit(out, new_init)
    return out, {
        "path": rd_path,
        "compression": kind,
        "old_fit": len(blob),
        "new_fit": len(out),
        "old_data": len(data),
        "new_data": len(new_data),
        "old_cpio": len(cpio),
        "new_cpio": len(new_cpio),
        "entries": len(entries),
    }


def verify_fit(blob, expected_init):
    root, _ = parse_fdt(blob)
    found = find_node(root, lambda n: getprop_str(n, "type") == "ramdisk")
    if not found:
        raise ValueError("verify: no ramdisk node")
    rd, _ = found
    data = rd.get("data")
    for child in rd.children:
        algo = getprop_str(child, "algo")
        value = child.get("value")
        if algo and value is not None:
            want = fit_digest(algo, data)
            if value != want:
                raise ValueError("verify: hash %s mismatch" % algo)
    kind, cpio = decompress_ramdisk(data)
    entries, _ = parse_cpio(cpio)
    for _, _, name, content in entries:
        if name in (b"init", b"./init"):
            if content != expected_init:
                raise ValueError("verify: /init content mismatch")
            break
    else:
        raise ValueError("verify: /init entry missing")
    return kind, data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--init-file", default=None,
                    help="use this file as /init instead of the built-in minimal script")
    args = ap.parse_args()

    new_init = NEW_INIT
    if args.init_file:
        with open(args.init_file, "rb") as fh:
            new_init = fh.read()
    with open(args.src, "rb") as fh:
        blob = fh.read()
    patched, info = patch_fit(blob, new_init)
    with open(args.dst, "wb") as fh:
        fh.write(patched)
    print("patched %s -> %s" % (args.src, args.dst))
    print("  ramdisk node : %s (%s)" % (info["path"], info["compression"]))
    print("  cpio         : %d -> %d bytes (%d entries)"
          % (info["old_cpio"], info["new_cpio"], info["entries"]))
    print("  ramdisk data : %d -> %d bytes" % (info["old_data"], info["new_data"]))
    print("  FIT total    : %d -> %d bytes" % (info["old_fit"], info["new_fit"]))
    print("  /init        : %d bytes: %s"
          % (len(new_init), new_init.decode("latin1").replace("\n", "\\n")))
    print("  hashes       : recomputed and verified")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print("ERROR: %s" % exc, file=sys.stderr)
        sys.exit(1)
