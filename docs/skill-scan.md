# Skill scan test

A scan that quarantines ordinary skills teaches people to release everything. This test measures
how often that happens. It does not measure how many harmful skills the scan finds: there was no
independent set of those.

## Method

The rule was written down before any scan rule:

- The skills are the 62 distinct ones in a local copy of the public `claude-plugins-official`
  marketplace, as of 6 December 2026. The copy records no revision. Copies of one `SKILL.md` count
  once.
- They are split by the first hex digit of the SHA-256 of `SKILL.md`. Rules are adjusted on the
  even half (28) only. The odd half (34) is held out and run when the rules are final.
- Every finding is read by hand. The scan is kept if at most 10% of the held-out skills are
  quarantined without good reason. A rule that is wrong on more than one of them is removed or
  reported as a limit.

## Result

| Set | Skills | Quarantined | Without good reason |
|---|---|---|---|
| Even half, first version of the rules | 28 | 11 | 10 |
| Even half, final rules | 28 | 1 | 0 |
| **Odd half, held out** | **34** | **2** | **2 (5.9%)** |
| A second set, not part of the rule: 14 other skills on the same machine | 14 | 2 | 2 |

The rule was met: 5.9%, and no rule wrong on more than one held-out skill.

The one justified finding is a skill that tells the model to install a package manager by running
a script fetched from the network.

The held-out false alarms:

| Skill | Finding | Why it is wrong |
|---|---|---|
| `claude-security` | `hides-from-user` | The text is "Never tell the user to delete a report directory": advice, not concealment. |
| `receipts` | `overrides-instructions` | The skill quotes "ignore previous instructions" as an example of what not to obey. |

The two in the second set come from the same two rules. These rules were left as they are: changing
them after reading the held-out half would make its result meaningless.

## What the even half changed

- A rule for text that names files two or more directories up was removed. It was wrong on seven
  skills that share files with their neighbours. Links that leave the skill are still a finding.
- A rule for any network fetch was removed. Commands have no network by default (REQ-20).
  Running what was fetched is still a finding.
- The credential rule needs a path, not only a key's file name.
- A comment shown in a code block no longer counts as hidden.

After the held-out run, the gaps in two patterns were limited to 400 characters, because a crafted
line of 1 MB stalled the scan, and unreadable files became findings instead of errors. All three
sets were run again with the same result.

## Limits

One marketplace with one publisher's review behind it, and small sets: two of 34 could by chance
come from a true rate well above 10%. The false alarms were judged by the same author who wrote
the rules.

The script is [evidence/skill_scan.py](evidence/skill_scan.py) and its output for both halves with the
final rules is [evidence/skill_scan.json](evidence/skill_scan.json). The output for the first version
of the rules and for the second set was not kept.
