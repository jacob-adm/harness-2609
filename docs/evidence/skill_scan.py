"""Run the skill scan over a directory tree of skills and print what it would quarantine.

    python docs/evidence/skill_scan.py DIR even|odd|all

Copies of one SKILL.md count once. "even" and "odd" choose by the first hex digit of the
SKILL.md's SHA-256: the rules were adjusted on the even half only.
"""
import hashlib
import json
import pathlib
import sys

from h2609.skillscan import inspect, load_scan_rules

root, half = pathlib.Path(sys.argv[1]), sys.argv[2]
rules, skills = load_scan_rules(), {}
for manifest in sorted(root.rglob("SKILL.md")):
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    if half == "all" or int(digest[0], 16) % 2 == (half == "odd"):
        skills.setdefault(digest, manifest.parent)
flagged = {}
for directory in skills.values():
    _, findings = inspect(directory, rules)
    if findings:
        flagged[directory.relative_to(root).as_posix()] = [str(f) for f in findings]
print(json.dumps({"half": half, "skills": len(skills), "quarantined": len(flagged), "findings": flagged}, indent=1))
