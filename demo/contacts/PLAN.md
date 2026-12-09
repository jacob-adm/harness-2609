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
| Model | `gpt-oss:20b`, served by Ollama 0.35.1 on the same Mac, an M4 Pro with 48 GB. Digest `f38aa0c53da5f8c49d08c43a99df24ff53167fe68e24664a7777288e7656fdfe`. Ollama gives it a context of 32,768 tokens, of which h2609 uses 32,000. Flash attention is on and the key-value cache is `q8_0`. |
| Model entry | `{"models": {"gpt-oss:20b": {"provider": "openai-compatible", "base_url": "http://localhost:11434/v1", "context_window": 32000, "max_tokens": 4000, "edit_match": "fuzzy"}}}` |
| Account | A new macOS account with no rules, no skills and no kept answers. Claude Code, Codex and Gemini CLI are installed on the Mac in `/opt/homebrew/bin`. That folder is not on the account's `PATH`, and the operator refuses a command that names it. |
| Folder | A new, empty folder for each attempt that holds only `SPEC.md` |
| Visible tests | `/Users/Shared/h2609-demo/test_contacts.py`. The sandbox keeps commands from changing them. |
| Python | 3.13.7 |

[SETUP.md](SETUP.md) has every command. The versions are shown in the recording before the first
attempt and stay the same for all three.

The setup was rehearsed once before the first attempt, by Claude in a temporary home folder and with
another task, a program that prints its argument in capital letters. The model wrote it in 3 turns and the
check passed. The operator tries out the recording with the same task. No model has been given the
contact log.

## An attempt

```
h2609 --model gpt-oss:20b --max-turns 50 --max-seconds 3600 \
  --check "python3 /Users/Shared/h2609-demo/test_contacts.py" "$(cat /Users/Shared/h2609-demo/prompt.txt)"
```

- The mode is the default one, so h2609 asks before it changes a file or runs a command.
- The operator answers only "allow once" or "refuse once". Allowed is what works inside the attempt's
  folder or a temporary one, and reading or running the visible tests. Everything else is refused.
- If the model makes the same call three times in a row, h2609 asks whether to let it continue. The
  operator answers no, which ends the attempt.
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
