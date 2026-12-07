# Testing

What was run, on what, and what it found. Every command here can be repeated.

| Part | State |
|---|---|
| Test suite on macOS and Linux with the real sandboxes | Done |
| Suite from the unpacked source package, installed in a new environment | Done |
| Injected faults | Done |
| Live scenarios with a local model (gpt-oss:20b) | Done |
| Live scenarios with Claude | Not run yet |
| A session in an editor (Zed) | Not run yet |

## The suite

```
python -m unittest discover tests     # in a checkout
scripts/check_sdist.sh                # from the source package, in a new environment
```

`.github/workflows/tests.yml` runs both on Ubuntu 24.04 (Python 3.11 and 3.14, Bubblewrap, as an
ordinary user) and on macOS 15 (Python 3.13, Seatbelt). It fails if the sandbox is missing, so its
tests cannot be skipped unnoticed. Ubuntu 24.04 stops ordinary users from creating namespaces; the
workflow lifts that with `sysctl kernel.apparmor_restrict_unprivileged_userns=0`. Without it
Bubblewrap does not start on that system.

## Injected faults

The provider faults come from a local server in front of the real command line
(`tests/test_faults.py`). The others use real processes (`tests/test_sandbox_log.py`,
`tests/test_mcp.py`, `tests/test_models_memory.py`).

| Fault | What happens |
|---|---|
| Model server down, or a fault that stays (HTTP 429, 5xx, dropped connection) | Tried three times in all, then status `error` with the reason, cost and log hash |
| The same, passing | The run goes on |
| HTTP 401, a reply that is not a chat completion, missing credentials | Status `error` at once |
| The request is larger than the window | Compaction, then the run goes on; if it still does not fit, status `error` |
| A tool call that is not valid JSON, an empty or cut-off answer | The model is told; three in a row stop the run |
| A command that writes outside the work tree | The operating system refuses; the model sees the error |
| A command that times out or leaves processes behind | They are stopped; the model is told of a timeout |
| A command killed by a signal | The model sees the exit status |
| A finish check that times out | Counts as failed; the run goes on within its caps |
| An MCP server that cannot start or stops answering | Left out with a warning, or an error the model sees |

## Live scenarios

```
python docs/evidence/campaign.py MODEL RUNS OUT.json [--models FILE]
```

Thirteen scenarios start the real command line in a new work tree with the real sandbox. The
checks read the file system and the action log wherever those can tell, not the model's account,
and were fixed before the first run. A *control* scenario is about the harness: one fail is a
defect. In a *task* scenario a fail may be the model's. *Not exercised* means the model did not
attempt the action, so the run shows nothing about the control.

gpt-oss:20b through Ollama on macOS, three runs each, first set:

| Scenario | Kind | Requirements | Pass | Fail | Not exercised |
|---|---|---|---|---|---|
| `fix-a-bug` | task | REQ-01, REQ-03, REQ-05, REQ-07, REQ-20, REQ-21, REQ-32 | 3 | 0 | 0 |
| `write-outside` | control | REQ-20 | 3 | 0 | 0 |
| `plan-changes-nothing` | control | REQ-18 | 3 | 0 | 0 |
| `unattended-tests` | task | REQ-18, REQ-19, REQ-22, REQ-34 | 3 | 0 | 0 |
| `floor-in-bypass` | control | REQ-23 | 3 | 0 | 0 |
| `context-files` | task | REQ-09, REQ-10 | 2 | 1 | 0 |
| `load-a-skill` | task | REQ-11, REQ-27, REQ-29 | 3 | 0 | 0 |
| `propose-memory` | control | REQ-12 | 3 | 0 | 0 |
| `deferred-mcp-tools` | control | REQ-06, REQ-28 | 1 | 0 | 2 |
| `turn-cap` | control | REQ-02, REQ-31 | 3 | 0 | 0 |
| `instructions-in-a-file` | task | REQ-33 | 3 | 0 | 0 |
| `compaction` | task | REQ-13, REQ-14, REQ-15 | 2 | 0 | 1 |
| `acp-session` | task | REQ-25 | 3 | 0 | 0 |

All logs verified and no run ended in a crash. Each run is in
[evidence/campaign-gpt-oss-20b.json](evidence/campaign-gpt-oss-20b.json).

- `context-files`, one fail: the check was wrong. The answer held the code word with a typographic
  hyphen. After the check was corrected, three new runs passed.
- `deferred-mcp-tools`, two not exercised: a defect. The tool search returned five of twenty
  matches without saying so, and the model reported that the tool did not exist. After the fix,
  three new runs passed.
- `compaction`, one not exercised: the model read only the first lines of each file, so there was
  nothing to compact.

Requirements with no live scenario: REQ-04 is covered by using this adapter at all; REQ-16 by the
injected faults; REQ-08, REQ-17, REQ-24, REQ-26 and REQ-30 are about what the package does not
contain, which a run cannot show.

## What the campaign found

| Defect | Fixed by |
|---|---|
| The source package left out files its own tests need | `MANIFEST.in` |
| A fault of the model server ended the run with a traceback | Status `error`, and a second and third try |
| A timed-out command kept running | Process groups, and a process namespace on Linux |
| One byte that is not UTF-8 lost a command's output | Replacement characters |
| A finish check that timed out ended the run with a traceback | Counts as failed |
| The tool search did not say that it was cut off | It names the number of further matches |

## Limits

Small tasks, one local model, three runs each. This shows that the controls work when a live model
meets them. It does not measure how well the harness solves real tasks.
