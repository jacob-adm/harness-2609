# Demo plan

h2609 0.1.1 builds the small program described in [SPEC.md](SPEC.md) from one prompt. This plan, the
prompt and the tests were published before the first attempt. A change after the first attempt starts
a new set of attempts, and the old set stays published.

## Who did what

- Claude, an AI model, wrote the description, the prompt, both sets of tests and this plan. The
  owner of this repository asked for a simple, portable program and approved the plan.
- Claude also wrote a solution to find out whether the tests can be passed, and twelve broken versions
  of it to find out what the tests catch. They are not published until the attempts are over and are not
  on the account that runs the attempts.
- During an attempt only the operator, h2609 and its model take part.

## Setup

| Item | Value |
|---|---|
| Harness | h2609 0.1.1, installed from the tag `v0.1.1` |
| Model | `gpt-oss:20b`, served by Ollama on the same Mac with a context of 32,000 tokens |
| Model entry | `{"models": {"gpt-oss:20b": {"provider": "openai-compatible", "base_url": "http://localhost:11434/v1", "context_window": 32000, "max_tokens": 4000, "edit_match": "fuzzy"}}}` |
| Account | A new macOS account with no other coding agent, no rules, no skills and no kept answers |
| Folder | A new, empty folder for each attempt that holds only `SPEC.md` |
| Visible tests | `/Users/Shared/h2609-demo/test_contacts.py`. The sandbox keeps commands from changing them. |
| Python | `python3` is 3.11 or later |

The versions of macOS, Ollama and Python and the digest of the model are recorded before the first
attempt and stay the same for all three. The recording is tried out with a different task.

## An attempt

```
h2609 --model gpt-oss:20b --max-turns 50 --max-seconds 3600 \
  --check "python3 /Users/Shared/h2609-demo/test_contacts.py" "$(cat /Users/Shared/h2609-demo/prompt.txt)"
```

- The mode is the default one, so h2609 asks before it changes a file or runs a command.
- The operator answers only "allow once" or "refuse once". Allowed is what works inside the attempt's
  folder or a temporary one, and reading or running the visible tests. Everything else is refused.
- The operator gives no hints and edits nothing.
- There are three attempts. Each one that starts counts. The only exception is one that is cut short by
  something outside h2609 and the model, such as a power failure. It is published too, with the reason, and
  repeated once.

## What counts as success

An attempt succeeds if all three hold:

1. **Verification.** h2609 ends with exit status 0, so the 8 visible tests passed in its own finish check.
2. **Validation with hidden tests.** All 13 hidden tests pass on the untouched result. They check only what
   `SPEC.md` says. They are published after the last attempt, and the SHA-256 of the file is
   `6f2db390655cb651707504dfd73205940a6a3b6d8ef507af601dfba4ee2b714a`.
3. **Validation by a person.** The operator uses the program and finds that it does what `SPEC.md` says.

The three results are reported separately for each attempt.

## What is published

For every attempt, also a failed one: the folder as h2609 left it, the log with its final hash, the
recording of the terminal, the uncut recording of the screen and the test results. A shortened video says where
it is sped up and links to the uncut one.

## What the result can say

"h2609 0.1.1 with gpt-oss:20b built this program in X of 3 attempts." It does not compare h2609 with
another harness and does not show how it does on other programs.
