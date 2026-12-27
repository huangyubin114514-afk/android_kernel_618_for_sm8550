#!/usr/bin/env python3
"""Filter prebuilt madrid (6.18.32) .ko modules against the current kernel's KMI CRCs.

Drops any madrid module whose versioned imports disagree with vmlinux or SoC Module.symvers
CRCs, plus any madrid module that depends on a symbol exported only by a dropped madrid module.
Prints diagnostic details to stderr and space-separated surviving module names to stdout.
"""
import importlib.util
import os
import sys


def load_crc_helpers():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("k618_stage_crc", os.path.join(here, "k618_stage_crc.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_ko(root, name):
    for sub in ("vendor_boot/ramdisk0/lib/modules", "vendor_dlkm/lib/modules", "system_dlkm/lib/modules"):
        p = os.path.join(root, sub, name + ".ko")
        if os.path.isfile(p):
            return p
    return None


def main(argv):
    if len(argv) < 4:
        print("usage: k618_madrid_filter.py <gki Module.symvers> <soc Module.symvers> <madrid_root> [mod...]", file=sys.stderr)
        return 2
    gki_sym, soc_sym, madrid_root = argv[1], argv[2], argv[3]
    wanted = argv[4:]
    crc_mod = load_crc_helpers()

    vmlinux = {}
    for line in open(gki_sym, encoding="utf-8", errors="replace"):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 3 and f[2].endswith("vmlinux"):
            vmlinux[f[1]] = int(f[0], 16)

    soc = {}
    if os.path.isfile(soc_sym):
        for line in open(soc_sym, encoding="utf-8", errors="replace"):
            f = line.rstrip("\n").split("\t")
            if len(f) >= 3:
                soc[f[1]] = int(f[0], 16)

    imp, exp = {}, {}
    for m in wanted:
        p = find_ko(madrid_root, m)
        if not p:
            print(f"madrid_filter: missing {m}.ko in {madrid_root}", file=sys.stderr)
            return 1
        b = open(p, "rb").read()
        S, secs = crc_mod.sections(b)
        imp[m] = crc_mod.imports(b, S)
        exp[m] = crc_mod.exports(b, S, secs)

    kept = list(wanted)
    dropped = {}
    while True:
        kept_exp = {}
        for m in kept:
            for s, c in exp[m].items():
                kept_exp.setdefault(s, set()).add(c)
        dropped_syms = set()
        for m in dropped:
            dropped_syms.update(exp[m].keys())

        newly_dropped = {}
        for m in kept:
            reasons = []
            for s, c in sorted(imp[m].items()):
                if s == "module_layout":
                    continue
                if s in vmlinux:
                    if vmlinux[s] != c:
                        reasons.append(f"{s}(vmlinux)")
                elif s in soc:
                    if soc[s] != c:
                        reasons.append(f"{s}(soc)")
                elif s in kept_exp:
                    if c not in kept_exp[s]:
                        reasons.append(f"{s}(madrid)")
                elif s in dropped_syms:
                    reasons.append(f"{s}(dropped-dep)")
            if reasons:
                newly_dropped[m] = reasons
        if not newly_dropped:
            break
        dropped.update(newly_dropped)
        kept = [m for m in kept if m not in newly_dropped]

    print(f"madrid_filter: kept {len(kept)}/{len(wanted)} modules: {' '.join(kept) or '-'}", file=sys.stderr)
    print(f"madrid_filter: dropped {len(dropped)}/{len(wanted)} modules (KMI CRC mismatch): {' '.join(sorted(dropped)) or '-'}", file=sys.stderr)
    for m in sorted(dropped):
        r = dropped[m]
        sample = ", ".join(r[:6]) + (f" (+{len(r) - 6} more)" if len(r) > 6 else "")
        print(f"  dropped {m}: {sample}", file=sys.stderr)
    print(" ".join(kept))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))