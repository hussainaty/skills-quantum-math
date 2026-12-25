---
name: qasm-verify
description: Verifies small quantum circuits written in OpenQASM 2 or 3 with an exact built-in simulator (numpy, up to 12 qubits) - proves two circuits are the same operation up to global phase, or produce the same state from |0...0>, checks ideal measurement probabilities against what the user expects, tests real-hardware or simulator counts against the ideal circuit, and names the most common Qiskit mistake, reversed bit order. Use when writing, optimising or transpiling a quantum circuit, when checking a textbook identity, or when hardware results look wrong.
metadata:
  short-description: Exact equivalence and probability checks for QASM circuits
---

# QASM verify

An AI can write a circuit that looks right and has one CNOT backwards. This skill simulates the circuit
exactly and gives a number: equal or not, and by how much. Needs `numpy` (`requirements.txt`).

## Run

```
python scripts/qasm_verify.py equiv  original.qasm optimised.qasm [--from-zero]
python scripts/qasm_verify.py probs  bell.qasm --expect "00:0.5,11:0.5"
python scripts/qasm_verify.py counts bell.qasm counts.json [--tvd 0.1]
python scripts/qasm_verify.py show   bell.qasm
```

- **Exit codes:** 0 PASS, 1 FAIL, 2 parse or usage error.
- **Bit order:** like Qiskit, qubit 0 is the rightmost character (`x q[0]` gives `01` on two qubits). When
  a comparison fails but passes with the strings reversed, the message says so.
- **`equiv`:** compares whole unitaries, `|Tr(Ua† Ub)| / 2^n`, where 1.0 means the same operation up to global phase.
  `--from-zero` compares only the output state from |0...0>, which is enough for state preparation.
- **`counts`:** a JSON object of bit string to count (or `{"counts": {...}}`, as Qiskit returns). PASS when
  the total variation distance from the ideal distribution is within `--tvd` (default 0.1; real hardware
  noise is often 0.02-0.1).
- **Supported:** `qreg`/`qubit[n]`, register broadcast (`h q;`), `gate` definitions, angles with `pi`,
  id x y z h s sdg t tdg sx rx ry rz p u1 u2 u3 u, cx cy cz ch crx cry crz cp cu1 cu3 ccx ccz swap cswap.
  Refused with exit 2, never skipped: `if`, `reset`, loops, and a gate on a qubit that was already measured.
  Noise is not modelled.

## How to use the result

1. After any circuit rewrite or optimisation, run `equiv` on the old and new versions before using the new one.
2. For a state-preparation task, run `probs` with the probabilities the user expects, written out by hand first.
3. For hardware results, run `counts`; a failure with "reversed" is a reading mistake, not a hardware fault.
4. Above 12 qubits, use a proper simulator (Qiskit Aer) or check sub-circuits separately.

## Measured

- **Unit tests** (`tests/`, 10): textbook identities (HZH = X, TT = S, CX from CZ, SWAP from 3 CX, Toffoli from
  CCZ, Rz(pi/2) = S up to phase), planted differences (reversed CNOT, S vs S†, wrong angle), custom and nested gates, refused statements,
  QASM 3 syntax, bit-order hint, rotation probabilities, angle-expression safety, CLI exit codes.
- **Lift** (`evals/two-rewrites`, 2026-12-25): measured with `skill-eval` on Linux, haiku, 3 runs per arm: no difference (3 of 3 both ways), but faster with the skill (median 13 s against 35 s): without it the model writes its own simulator.
