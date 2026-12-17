#!/usr/bin/env python3
"""Chen scan chain vao netlist gate-level do Yosys sinh ra (thu vien Nangate).

  1. Thay moi flip-flop thuong (DFFR_X1) bang scan flip-flop (SDFFR_X1)
  2. Them 3 chan scan vao module: scan_in, scan_enable, scan_out
  3. Noi cac scan FF thanh chuoi dich:
         scan_in -> SI[0] ; Q[0] -> SI[1] ; ... ; Q[n-1] -> scan_out
"""

import re
import sys
import argparse

FF_FROM = "DFFR_X1"
FF_TO   = "SDFFR_X1"


def find_ffs(text, ff_type):
    pat = re.compile(r"\b" + ff_type + r"\s+(\S+)\s*\((.*?)\)\s*;", re.DOTALL)
    return [(m.group(1), m.group(2), m.span()) for m in pat.finditer(text)]


def get_conn(body, pin):
    m = re.search(r"\." + pin + r"\s*\(([^)]*)\)", body)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="netlist dau vao")
    ap.add_argument("dst", help="netlist dau ra co scan chain")
    ap.add_argument("--si", default="scan_in")
    ap.add_argument("--se", default="scan_enable")
    ap.add_argument("--so", default="scan_out")
    args = ap.parse_args()

    text = open(args.src).read()
    ffs = find_ffs(text, FF_FROM)
    if not ffs:
        sys.exit("Khong tim thay flip-flop %s nao trong netlist." % FF_FROM)

    print("Tim thay %d flip-flop %s:" % (len(ffs), FF_FROM))
    chain = []
    for inst, body, _ in ffs:
        q = get_conn(body, "Q")
        chain.append((inst, q))
        print("   %-6s  Q -> %s" % (inst, q.strip()))

    # thay the tung FF, duyet nguoc de vi tri khong bi lech
    for idx in range(len(ffs) - 1, -1, -1):
        inst, body, (s, e) = ffs[idx]
        si_src = args.si if idx == 0 else chain[idx - 1][1]
        new_body = body.rstrip()
        if not new_body.endswith(","):
            new_body += ","
        new_body += "\n    .SE(%s),\n    .SI(%s)\n  " % (args.se, si_src)
        text = text[:s] + "%s %s (%s);" % (FF_TO, inst, new_body) + text[e:]

    # them chan scan vao danh sach port
    text = re.sub(
        r"(module\s+\w+\s*\()([^)]*)(\))",
        lambda m: m.group(1) + m.group(2).rstrip()
        + ", %s, %s, %s" % (args.si, args.se, args.so) + m.group(3),
        text, count=1)

    # khai bao chan scan
    decl = ("\n  input %s;\n  wire %s;\n  input %s;\n  wire %s;\n"
            "  output %s;\n  wire %s;\n") % (
        args.si, args.si, args.se, args.se, args.so, args.so)
    text = re.sub(r"(module\s+\w+\s*\([^)]*\)\s*;)", r"\1" + decl, text, count=1)

    # noi dau cuoi chuoi ra scan_out
    text = text.replace("endmodule",
                        "  assign %s = %s;\nendmodule" % (args.so, chain[-1][1]), 1)

    open(args.dst, "w").write(text)
    print("")
    print("Scan chain: %s -> %s -> %s" % (
        args.si, " -> ".join(c[1].strip() for c in chain), args.so))
    print("Do dai chuoi: %d bit" % len(chain))
    print("Da ghi: %s" % args.dst)


if __name__ == "__main__":
    main()
