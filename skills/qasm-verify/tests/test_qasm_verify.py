import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import qasm_verify as qv  # noqa: E402

HDR = 'OPENQASM 2.0;\ninclude "qelib1.inc";\n'


def C(body, n=2):
    return qv.Circuit(HDR + f"qreg q[{n}];\ncreg c[{n}];\n" + body)


class Equivalence(unittest.TestCase):
    def assertEquiv(self, a, b, expected=True):
        ok, overlap = qv.equivalent(a, b)
        self.assertEqual(ok, expected, overlap)

    def test_identities_hold(self):
        self.assertEquiv(C("h q[0]; z q[0]; h q[0];", 1), C("x q[0];", 1))
        self.assertEquiv(C("t q[0]; t q[0];", 1), C("s q[0];", 1))
        self.assertEquiv(C("h q[1]; cz q[0],q[1]; h q[1];"), C("cx q[0],q[1];"))
        self.assertEquiv(C("cx q[0],q[1]; cx q[1],q[0]; cx q[0],q[1];"), C("swap q[0],q[1];"))
        self.assertEquiv(C("rz(pi/2) q[0];", 1), C("s q[0];", 1))          # equal up to global phase
        self.assertEquiv(C("u3(pi/2,0,pi) q[0];", 1), C("h q[0];", 1))

    def test_differences_are_caught(self):
        self.assertEquiv(C("cx q[0],q[1];"), C("cx q[1],q[0];"), False)
        self.assertEquiv(C("s q[0];", 1), C("sdg q[0];", 1), False)
        self.assertEquiv(C("rx(pi/2) q[0];", 1), C("rx(pi/3) q[0];", 1), False)

    def test_toffoli_and_custom_gate(self):
        a = C("gate mycx a,b { h b; cz a,b; h b; }\nmycx q[0],q[1];")
        self.assertEquiv(a, C("cx q[0],q[1];"))
        self.assertEquiv(C("ccx q[0],q[1],q[2];", 3), C("h q[2]; ccz q[0],q[1],q[2]; h q[2];", 3))

    def test_nested_gates_with_the_same_parameter_name(self):
        a = C("gate inner(t) a { rz(t) a; }\ngate outer(t) a { barrier a; inner(t/2) a; }\nouter(pi) q[0];", 1)
        self.assertEquiv(a, C("rz(pi/2) q[0];", 1))
        self.assertEquiv(a, C("rz(pi) q[0];", 1), False)

    def test_register_broadcast_and_qasm3(self):
        a = qv.Circuit("OPENQASM 3.0;\nqubit[2] q;\nh q;\n")
        self.assertAlmostEqual(sum(a.probs().values()), 1.0)
        self.assertEqual(len(a.probs()), 4)


class Probabilities(unittest.TestCase):
    def test_bell_and_bit_order(self):
        bell = C("h q[0]; cx q[0],q[1]; measure q -> c;")
        self.assertEqual(qv.compare(bell.probs(), qv.parse_expect("00:0.5,11:0.5"), 1e-6)[0], "PASS")
        one = C("x q[0];")                       # qubit 0 set -> "01" in Qiskit order
        self.assertEqual(one.probs(), {"01": 1.0})
        status, msg = qv.compare(one.probs(), {"10": 1.0}, 1e-6)
        self.assertEqual(status, "FAIL")
        self.assertIn("reversed", msg)

    def test_rotation_probabilities(self):
        p = C(f"ry({2 * math.asin(math.sqrt(0.3))}) q[0];", 1).probs()
        self.assertAlmostEqual(p["1"], 0.3, places=9)

    def test_errors(self):
        with self.assertRaises(ValueError):
            C("foo q[0];")
        with self.assertRaises(ValueError):
            C("h q[5];")
        with self.assertRaises(ValueError):
            C("rx(__import__('os')) q[0];")

    def test_unsupported_statements_are_refused_not_dropped(self):
        for body in ("x q[0]; reset q[0];", "if(c==1) x q[0];", "measure q[0] -> c[0]; x q[0];", "c = measure q; h q[1];"):
            with self.assertRaises(ValueError, msg=body):
                C(body)
        self.assertEqual(C("x q[0]; measure q[0] -> c[0]; x q[1]; measure q[1] -> c[1];").probs(), {"11": 1.0})
        self.assertEqual(C("x q[0]; c = measure q;").measured, [0, 1])


class Cli(unittest.TestCase):
    def test_counts_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            ghz = Path(d, "ghz.qasm")
            ghz.write_text(HDR + "qreg q[3];\ncreg c[3];\nh q[0];\ncx q[0],q[1];\ncx q[1],q[2];\nmeasure q -> c;\n", encoding="utf-8")
            good = Path(d, "good.json"); good.write_text(json.dumps({"000": 489, "111": 498, "010": 13}), encoding="utf-8")
            bad = Path(d, "bad.json"); bad.write_text(json.dumps({"counts": {"000": 500, "001": 500}}), encoding="utf-8")
            self.assertEqual(qv.main(["counts", str(ghz), str(good)]), 0)
            self.assertEqual(qv.main(["counts", str(ghz), str(bad)]), 1)
            self.assertEqual(qv.main(["probs", str(ghz), "--expect", "000:0.5,111:0.5"]), 0)
            other = Path(d, "o.qasm"); other.write_text(HDR + "qreg q[3];\nh q[0];\ncx q[0],q[2];\ncx q[0],q[1];\n", encoding="utf-8")
            self.assertEqual(qv.main(["equiv", str(ghz), str(other)]), 1)                  # different operations
            self.assertEqual(qv.main(["equiv", "--from-zero", str(ghz), str(other)]), 0)   # same GHZ state
            self.assertEqual(qv.main(["show", str(Path(d, "missing.qasm"))]), 2)


if __name__ == "__main__":
    unittest.main()
