#!/usr/bin/env python3
"""Fault simulator + do fault coverage cho s27 o che do full scan.

Mo hinh: stuck-at tren tung net (SA0 / SA1).
Mach duoc "cat" tai flip-flop:
    PPI = dau ra flip-flop (G5,G6,G7)  -> coi nhu dau vao
    PPO = dau vao flip-flop (G10,G11,G13) -> coi nhu dau ra
"""

from itertools import product

# ---------------------------------------------------------------- mo ta mach
# (net_dau_ra, loai_cong, [cac_net_dau_vao])   -- da sap theo thu tu phu thuoc
GATES = [
    ("G14", "NOT",  ["G0"]),
    ("G8",  "AND",  ["G14", "G6"]),
    ("G12", "NOR",  ["G1", "G7"]),
    ("G13", "NOR",  ["G2", "G12"]),
    ("G15", "OR",   ["G12", "G8"]),
    ("G16", "OR",   ["G3", "G8"]),
    ("G9",  "NAND", ["G16", "G15"]),
    ("G11", "NOR",  ["G5", "G9"]),
    ("G10", "NOR",  ["G14", "G11"]),
    ("G17", "NOT",  ["G11"]),
]

PI  = ["G0", "G1", "G2", "G3"]        # dau vao chinh
PPI = ["G5", "G6", "G7"]              # dau ra flip-flop
PPO = ["G10", "G11", "G13"]           # dau vao flip-flop
PO  = ["G17"]                         # dau ra chinh

NETS = PI + PPI + [g[0] for g in GATES]
NETS = sorted(set(NETS), key=lambda n: int(n[1:]))

REACHABLE_6 = [(0,0,0), (0,0,1), (0,1,0), (0,1,1), (1,0,0), (1,0,1)]
ALL_8       = list(product([0, 1], repeat=3))
ALL_PI      = list(product([0, 1], repeat=4))


def op(kind, vals):
    if kind == "NOT":  return 1 - vals[0]
    if kind == "AND":  return int(all(vals))
    if kind == "OR":   return int(any(vals))
    if kind == "NAND": return 1 - int(all(vals))
    if kind == "NOR":  return 1 - int(any(vals))
    raise ValueError(kind)


def simulate(pi_vals, ppi_vals, stuck=None):
    """Tinh gia tri moi net. stuck = (ten_net, gia_tri) hoac None."""
    v = {}

    def put(net, val):
        # net bi ket thi ghi de -> moi noi doc net nay deu thay gia tri ket
        if stuck is not None and stuck[0] == net:
            val = stuck[1]
        v[net] = val

    for n, x in zip(PI,  pi_vals):  put(n, x)
    for n, x in zip(PPI, ppi_vals): put(n, x)
    for out, kind, ins in GATES:
        put(out, op(kind, [v[i] for i in ins]))
    return v


def fault_list():
    return [(n, s) for n in NETS for s in (0, 1)]


def run(observe, ppi_states, label):
    detected, undetected, vec_of = [], [], {}
    for f in fault_list():
        hit = None
        for pv in ALL_PI:
            for sv in ppi_states:
                good = simulate(pv, sv)
                bad  = simulate(pv, sv, stuck=f)
                if any(good[o] != bad[o] for o in observe):
                    hit = (pv, sv)
                    break
            if hit:
                break
        if hit:
            detected.append(f)
            vec_of[f] = hit
        else:
            undetected.append(f)

    total = len(fault_list())
    print("=== %s ===" % label)
    print("  quan sat : %s" % ", ".join(observe))
    print("  trang thai PPI cho phep : %d" % len(ppi_states))
    print("  coverage : %d/%d = %.2f%%"
          % (len(detected), total, 100.0 * len(detected) / total))
    if undetected:
        print("  bo sot   : %s"
              % ", ".join("%s/SA%d" % f for f in undetected))
    else:
        print("  bo sot   : khong co")
    print()
    return detected, undetected, vec_of


def compact(detected, vec_of, observe, ppi_states):
    """Tim tap vector nho (greedy) van giu nguyen coverage."""
    remaining = set(detected)
    chosen = []
    while remaining:
        best, best_hit = None, set()
        for pv in ALL_PI:
            for sv in ppi_states:
                hit = set()
                for f in remaining:
                    good = simulate(pv, sv)
                    bad  = simulate(pv, sv, stuck=f)
                    if any(good[o] != bad[o] for o in observe):
                        hit.add(f)
                if len(hit) > len(best_hit):
                    best, best_hit = (pv, sv), hit
        chosen.append((best, len(best_hit)))
        remaining -= best_hit
    return chosen


if __name__ == "__main__":
    print("So net        : %d  (%s)" % (len(NETS), ", ".join(NETS)))
    print("So fault      : %d" % len(fault_list()))
    print("So vector     : %d  (2^4 PI x 2^3 PPI)" % (16 * 8))
    print()

    det_scan, _, vec_scan = run(PO + PPO, ALL_8, "FULL SCAN")
    run(PO, REACHABLE_6, "KHONG SCAN (1 chu ky, chi PO)")

    print("=== Nen tap pattern (full scan) ===")
    for i, ((pv, sv), n) in enumerate(
            compact(det_scan, vec_scan, PO + PPO, ALL_8), 1):
        print("  pattern %d: PI=%d%d%d%d PPI=%d%d%d  -> bat them %2d fault"
              % ((i,) + pv + sv + (n,)))
