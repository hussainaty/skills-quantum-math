# Quantum theory mathematics

Area 9 of 10 under [ai-agent-skills](https://github.com/hussainaty/ai-agent-skills), which installs every area together.

## Skills

- [`qasm-verify`](skills/qasm-verify): exact equivalence and probability checks for OpenQASM circuits up to 12 qubits

Every script is read-only and tested; `SKILL.md` says what was measured and what was not.

## Check

```
python tools/validate_skills.py skills
python tools/skill_pack.py verify
```
