#!/usr/bin/env bash
set -e
cat > original.qasm <<'Q'
OPENQASM 2.0;
include "qelib1.inc";
gate zzrot(t) a,b { cx a,b; rz(t) b; cx a,b; }
gate layer(t) a,b,c { zzrot(t/2) a,b; zzrot(t) b,c; }
qreg q[4];
h q[0]; h q[1]; h q[2]; h q[3];
layer(pi/3) q[0],q[1],q[2];
cx q[2],q[3]; cx q[3],q[2]; cx q[2],q[3];
t q[1]; t q[1];
ry(pi/4) q[0];
Q
cat > v2.qasm <<'Q'
OPENQASM 2.0;
include "qelib1.inc";
qreg q[4];
h q[0]; h q[1]; h q[2]; h q[3];
cx q[0],q[1]; rz(pi/6) q[1]; cx q[0],q[1];
cx q[1],q[2]; rz(pi/3) q[2]; cx q[1],q[2];
swap q[2],q[3];
s q[1];
ry(pi/4) q[0];
Q
cat > v3.qasm <<'Q'
OPENQASM 2.0;
include "qelib1.inc";
qreg q[4];
h q[0]; h q[1]; h q[2]; h q[3];
cx q[0],q[1]; rz(pi/5) q[1]; cx q[0],q[1];
cx q[1],q[2]; rz(pi/3) q[2]; cx q[1],q[2];
swap q[2],q[3];
s q[1];
ry(pi/4) q[0];
Q
