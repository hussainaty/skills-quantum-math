#!/usr/bin/env python3
"""Verify small quantum circuits written in OpenQASM 2 (or the same subset of OpenQASM 3).

  equiv  a.qasm b.qasm                     same unitary up to global phase?
  probs  c.qasm --expect "00:0.5,11:0.5"   ideal measurement probabilities match?
  counts c.qasm counts.json [--tvd 0.1]    hardware/simulator counts consistent with the ideal circuit?
  show   c.qasm                            print the ideal probabilities

Bit strings are written like Qiskit: qubit 0 is the RIGHTMOST bit. Exit codes: 0 PASS, 1 FAIL, 2 error.
Needs numpy. Up to 12 qubits.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

MAX_QUBITS = 12
S2 = 1 / math.sqrt(2)


def _u(theta, phi, lam):
    return np.array([[math.cos(theta / 2), -np.exp(1j * lam) * math.sin(theta / 2)],
                     [np.exp(1j * phi) * math.sin(theta / 2), np.exp(1j * (phi + lam)) * math.cos(theta / 2)]])


def _rx(t): return np.array([[math.cos(t / 2), -1j * math.sin(t / 2)], [-1j * math.sin(t / 2), math.cos(t / 2)]])
def _ry(t): return np.array([[math.cos(t / 2), -math.sin(t / 2)], [math.sin(t / 2), math.cos(t / 2)]])
def _rz(t): return np.array([[np.exp(-0.5j * t), 0], [0, np.exp(0.5j * t)]])
def _p(t): return np.array([[1, 0], [0, np.exp(1j * t)]])


ONE = {
    "id": lambda: np.eye(2), "x": lambda: np.array([[0, 1], [1, 0]]), "y": lambda: np.array([[0, -1j], [1j, 0]]),
    "z": lambda: np.diag([1, -1]), "h": lambda: np.array([[S2, S2], [S2, -S2]]), "s": lambda: np.diag([1, 1j]),
    "sdg": lambda: np.diag([1, -1j]), "t": lambda: np.diag([1, np.exp(1j * math.pi / 4)]),
    "tdg": lambda: np.diag([1, np.exp(-1j * math.pi / 4)]), "sx": lambda: 0.5 * np.array([[1 + 1j, 1 - 1j], [1 - 1j, 1 + 1j]]),
    "rx": _rx, "ry": _ry, "rz": _rz, "p": _p, "u1": _p, "phase": _p,
    "u2": lambda phi, lam: _u(math.pi / 2, phi, lam), "u3": _u, "u": _u, "U": _u,
}
# controlled gates: name -> (number of controls, target 1-qubit gate)
CTRL = {"cx": (1, "x"), "CX": (1, "x"), "cy": (1, "y"), "cz": (1, "z"), "ch": (1, "h"), "crx": (1, "rx"), "cry": (1, "ry"),
        "crz": (1, "rz"), "cp": (1, "p"), "cu1": (1, "p"), "cphase": (1, "p"), "cu3": (1, "u3"), "ccx": (2, "x"), "ccz": (2, "z")}
IGNORED = {"barrier", "creg", "bit", "OPENQASM", "include"}
REFUSED = {"if", "else", "reset", "for", "while", "opaque"}        # simulating without them would answer for another circuit


def _angle(expr: str, env: dict) -> float:
    e = expr.strip().replace("pi", str(math.pi)).replace("π", str(math.pi))
    for k, v in env.items():
        e = re.sub(rf"\b{re.escape(k)}\b", f"({v})", e)
    if not re.fullmatch(r"[0-9eE.+\-*/() ]+", e):
        raise ValueError(f"cannot evaluate angle '{expr}'")
    return float(eval(e, {"__builtins__": {}}, {}))  # noqa: S307 - digits and operators only (checked above)


class Circuit:
    def __init__(self, text: str):
        self.regs: dict[str, tuple[int, int]] = {}
        self.n = 0
        self.ops: list[tuple[str, list[float], list[int]]] = []
        self.gates: dict[str, tuple[list[str], list[str], list[str]]] = {}
        self.measured: list[int] = []
        self._parse(text)

    def _qubits(self, arg: str, local: dict | None = None) -> list[int]:
        arg = arg.strip()
        if local is not None and arg in local:
            return [local[arg]]
        m = re.fullmatch(r"(\w+)\s*\[\s*(\d+)\s*\]", arg)
        if m:
            name, i = m.group(1), int(m.group(2))
            if name not in self.regs or i >= self.regs[name][1]:
                raise ValueError(f"unknown qubit {arg}")
            return [self.regs[name][0] + i]
        if arg in self.regs:
            off, size = self.regs[arg]
            return list(range(off, off + size))
        raise ValueError(f"unknown qubit {arg}")

    def _parse(self, text: str):
        text = re.sub(r"//[^\n]*", "", text)
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        # custom gate definitions: gate name(params) args { body }
        for m in re.finditer(r"\bgate\s+(\w+)\s*(?:\(([^)]*)\))?\s*([^{]*)\{([^}]*)\}", text):
            params = [p.strip() for p in (m.group(2) or "").split(",") if p.strip()]
            args = [a.strip() for a in m.group(3).split(",") if a.strip()]
            body = [s.strip() for s in m.group(4).split(";") if s.strip()]
            self.gates[m.group(1)] = (params, args, body)
        text = re.sub(r"\bgate\s+\w+[^{]*\{[^}]*\}", "", text)
        for stmt in (s.strip() for s in text.split(";")):
            if not stmt:
                continue
            m = re.fullmatch(r"(?:qreg\s+(\w+)\s*\[\s*(\d+)\s*\]|qubit\s*\[\s*(\d+)\s*\]\s*(\w+)|qubit\s+(\w+))", stmt)
            if m:
                name = m.group(1) or m.group(4) or m.group(5)
                size = int(m.group(2) or m.group(3) or 1)
                self.regs[name] = (self.n, size)
                self.n += size
                if self.n > MAX_QUBITS:
                    raise ValueError(f"more than {MAX_QUBITS} qubits")
                continue
            word = re.match(r"[A-Za-z_]\w*", stmt)
            if not word:
                continue
            if word.group(0) in REFUSED:
                raise ValueError(f"'{word.group(0)}' is not supported: the result would be for a different circuit")
            mm = re.search(r"\bmeasure\s+(.+?)\s*(?:->.*)?$", stmt, re.S)      # measure q -> c;  c = measure q;  measure q;
            if mm:
                self.measured += self._qubits(mm.group(1))
                continue
            if word.group(0) in IGNORED:
                continue
            self._apply(stmt, {}, None)

    def _apply(self, stmt: str, env: dict, local: dict | None):
        m = re.fullmatch(r"(\w+)\s*(?:\(([^)]*)\))?\s*(.*)", stmt, re.S)
        if not m:
            raise ValueError(f"cannot parse '{stmt}'")
        name, params, args = m.group(1), m.group(2), m.group(3)
        if name == "barrier":                          # allowed inside gate bodies, changes nothing
            return
        if name in REFUSED or name == "measure":
            raise ValueError(f"'{name}' is not supported inside a gate")
        angles = [_angle(p, env) for p in params.split(",")] if params and params.strip() else []
        qlists = [self._qubits(a, local) for a in args.split(",") if a.strip()]
        if name in self.gates:
            pnames, anames, body = self.gates[name]
            width = max(len(q) for q in qlists)
            for k in range(width):
                bound = {a: (q[k] if len(q) > 1 else q[0]) for a, q in zip(anames, qlists)}
                for s in body:
                    self._apply(s, dict(zip(pnames, angles)), bound)     # a body sees only its own parameters
            return
        if name not in ONE and name not in CTRL and name not in {"swap", "cswap"}:
            raise ValueError(f"unsupported gate '{name}'")
        width = max(len(q) for q in qlists)            # broadcast over registers: h q;  cx a, b;
        for k in range(width):
            qs = [q[k] if len(q) > 1 else q[0] for q in qlists]
            if set(qs) & set(self.measured):
                raise ValueError(f"'{name}' acts on a qubit that was already measured: mid-circuit measurement is not supported")
            self.ops.append((name, angles, qs))

    # ---- simulation
    def unitary(self) -> np.ndarray:
        dim = 2 ** self.n
        u = np.eye(dim, dtype=complex)
        for op in self.ops:
            u = self._apply_op(u, op)
        return u

    def state(self) -> np.ndarray:
        psi = np.zeros(2 ** self.n, dtype=complex)
        psi[0] = 1
        for op in self.ops:
            psi = self._apply_op(psi[:, None], op)[:, 0]
        return psi

    def _apply_op(self, m: np.ndarray, op) -> np.ndarray:
        name, angles, qs = op
        n = self.n
        if name in {"swap", "cswap"}:
            *ctrl, a, b = qs
            idx = np.arange(2 ** n)
            ok = np.all([(idx >> c) & 1 for c in ctrl], axis=0) if ctrl else np.ones_like(idx, bool)
            ba, bb = (idx >> a) & 1, (idx >> b) & 1
            perm = np.where(ok & (ba != bb), idx ^ (1 << a) ^ (1 << b), idx)
            return m[perm]
        if name in CTRL:
            nc, base = CTRL[name]
            ctrl, tgt = qs[:nc], qs[nc]
            g = ONE[base](*angles)
        else:
            ctrl, tgt = [], qs[0]
            g = ONE[name](*angles)
        idx = np.arange(2 ** n)
        sel = (((idx >> tgt) & 1) == 0)
        for c in ctrl:
            sel &= ((idx >> c) & 1) == 1
        i0 = idx[sel]
        i1 = i0 | (1 << tgt)
        out = m.copy()
        out[i0] = g[0, 0] * m[i0] + g[0, 1] * m[i1]
        out[i1] = g[1, 0] * m[i0] + g[1, 1] * m[i1]
        return out

    def probs(self) -> dict[str, float]:
        p = np.abs(self.state()) ** 2
        return {format(i, f"0{self.n}b"): float(v) for i, v in enumerate(p) if v > 1e-12}


def equivalent(a: Circuit, b: Circuit, tol: float = 1e-8, from_zero: bool = False) -> tuple[bool, float]:
    if a.n != b.n:
        raise ValueError(f"different qubit counts: {a.n} vs {b.n}")
    if from_zero:                                   # same output state from |0...0>, up to global phase
        overlap = abs(np.vdot(a.state(), b.state()))
        return bool(abs(overlap - 1) < tol), float(overlap)
    ua, ub = a.unitary(), b.unitary()
    overlap = abs(np.trace(ua.conj().T @ ub)) / ua.shape[0]        # 1.0 means equal up to a global phase
    return bool(abs(overlap - 1) < tol), float(overlap)


def parse_expect(text: str) -> dict[str, float]:
    out = {}
    for part in text.split(","):
        k, _, v = part.partition(":")
        out[k.strip().strip("|>")] = float(v)
    return out


def tvd(p: dict[str, float], q: dict[str, float]) -> float:
    keys = set(p) | set(q)
    return 0.5 * sum(abs(p.get(k, 0) - q.get(k, 0)) for k in keys)


def compare(ideal: dict[str, float], got: dict[str, float], tol: float) -> tuple[str, str]:
    d = tvd(ideal, got)
    if d <= tol:
        return "PASS", f"distance {d:.4f} <= {tol}"
    flipped = {k[::-1]: v for k, v in got.items()}
    if tvd(ideal, flipped) <= tol:
        return "FAIL", (f"distance {d:.4f}, but {tvd(ideal, flipped):.4f} with the bit strings reversed: "
                        "qubit 0 is the rightmost bit in Qiskit's notation")
    return "FAIL", f"distance {d:.4f} > {tol}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("equiv"); e.add_argument("a", type=Path); e.add_argument("b", type=Path)
    e.add_argument("--from-zero", action="store_true", help="compare output states from |0...0> instead of whole unitaries")
    p = sub.add_parser("probs"); p.add_argument("c", type=Path); p.add_argument("--expect", required=True); p.add_argument("--tol", type=float, default=1e-6)
    c = sub.add_parser("counts"); c.add_argument("c", type=Path); c.add_argument("counts", type=Path); c.add_argument("--tvd", type=float, default=0.1)
    s = sub.add_parser("show"); s.add_argument("c", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "equiv":
            ok, ov = equivalent(Circuit(a.a.read_text(encoding="utf-8")), Circuit(a.b.read_text(encoding="utf-8")), from_zero=a.from_zero)
            what = "|<a|b>| from |0...0>" if a.from_zero else "|Tr(Ua^† Ub)|/2^n"
            print(f"{'PASS' if ok else 'FAIL'}  equiv  {what} = {ov:.6f}" + ("" if ok else " (1.0 means equal)"))
            return 0 if ok else 1
        circ = Circuit(a.c.read_text(encoding="utf-8"))
        ideal = circ.probs()
        if a.cmd == "show":
            for k, v in sorted(ideal.items()):
                print(f"{k}  {v:.6f}")
            return 0
        if a.cmd == "probs":
            status, msg = compare(ideal, parse_expect(a.expect), a.tol)
        else:
            raw = json.loads(a.counts.read_text(encoding="utf-8"))
            raw = raw.get("counts", raw)
            shots = sum(raw.values())
            if shots <= 0:
                raise ValueError("no counts")
            got = {k.replace(" ", ""): v / shots for k, v in raw.items()}
            if any(len(k) != circ.n for k in got):
                raise ValueError(f"count keys must have {circ.n} bits")
            status, msg = compare(ideal, got, a.tvd)
            msg += f" over {shots} shots"
        print(f"{status:<5} {a.cmd}  {msg}")
        return 0 if status == "PASS" else 1
    except (OSError, ValueError, KeyError, TypeError) as ex:
        print(f"error: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
