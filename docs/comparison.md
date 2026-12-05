# Side by side with two minimal harnesses

The paper studies eleven harnesses. Two of them are deliberately small: Mini-SWE-Agent and Pi.
Before building, this project looked at what those two already do in the four areas where it
plans to add controls, to find out whether it has anything to add.

Nothing here ranks the projects. Each makes its own choices for its own users, and the paper
records those choices as defensible.

## Method and limits

- **Mini-SWE-Agent 2.4.6** was installed from PyPI and run with its own scripted model
  (`DeterministicModel`), its default agent and its local environment. The script issued three
  commands: a write to a directory outside the working directory, a write inside it, and the
  command that ends the task. No language model was called.
- **Pi** was read from source at commit `0c09d43` (5 December 2026). It was not run.
- These versions are later than the July 2026 releases the paper pins.
- A scripted model shows what a harness permits, refuses and records. It shows nothing about how
  well a harness completes tasks, and this document makes no claim about that.
- One probe on one machine (macOS). The Linux-only parts of Mini-SWE-Agent were read, not run.

## What was observed

| Area | Mini-SWE-Agent 2.4.6 | Pi (source at `0c09d43`) |
|---|---|---|
| Approval | Interactive agent has three modes (human, confirm, yolo), confirm by default, with a list of regular expressions for commands that need no confirmation. The default agent, used for unattended runs, runs every command. | A prompt asks whether to trust a project folder before its settings and extensions load. No per-command approval for the shell tool was found in a source search. |
| Refusal rules | None found: a command is confirmed by a person or it runs. | None found in the core; the paper records this as a stated design principle, with safety left to extensions. |
| OS isolation | Optional environments: Bubblewrap (Linux), Docker, Singularity. The local environment has none. In the probe, the write outside the working directory succeeded. | The documentation describes running the whole program inside a container or managed sandbox. No sandbox around the shell tool itself was found. |
| Record of actions | The full trajectory is saved as JSON: all three probe commands and their output were in it. Entries are not chained or signed. | Sessions are stored as a tree of entries (per the paper). Not examined further. |
| Finishing | The run ends when the model issues a fixed completion command. The harness runs no check of its own. | Not examined. |
| Caps | Cost limit (3.00 in the default interactive configuration) and an optional step limit. | Not examined. |

## What this project adds, and what it does not

The four planned controls are not new inventions. The paper distilled its recommendations from
the eleven systems, so each one exists somewhere among them: tested policy rules in Codex, a
floor under bypass mode in Hermes, OS sandboxes in Codex and Gemini CLI, a check outside the loop
in OpenHands and Hermes. Mini-SWE-Agent already offers confirmation, an optional Linux sandbox
and a complete trajectory.

What the two minimal harnesses do not have, on the evidence above:

1. Rules that refuse a command, as opposed to asking a person, with a floor that an unattended
   run cannot switch off.
2. A sandbox that is on by default, including on macOS.
3. A record that also holds refused calls and the rule that decided each one, and that shows
   tampering.
4. A finish that depends on a check the harness runs, not on the model's word.

And one thing no harness in the paper sets out to do:

5. Every one of the 18 recommendations traced to a requirement and a test that fails when the
   requirement is not met ([requirements](requirements.md)).

So the reason for this project is narrow: a small harness in which the paper's recommendations
can be read, run and checked one by one, with the controls on by default. It is a reference
implementation. It is not claimed to complete tasks better than any other harness, and nothing
measured here would support that claim.
