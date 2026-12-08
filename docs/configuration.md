# Configuration

Everything is in `~/.config/h2609/`. A repository cannot change it, and the file tools and commands
in the sandbox cannot write there.

## Models

Model calls go to the Anthropic API through its Python client, which finds an API key in the
environment or the sign-in of the `ant` command-line tool. The key is read from `ANTHROPIC_API_KEY`.
The default model is `claude-opus-5-5`.

Everything that differs between models is in `h2609/models.json`. To add a model, or a server that
speaks the OpenAI chat-completions protocol, put an entry in `~/.config/h2609/models.json`:

```json
{"models": {"gpt-oss:20b": {"provider": "openai-compatible",
                            "base_url": "http://localhost:11434/v1",
                            "context_window": 32000, "max_tokens": 4000}}}
```

Then run `h2609 --model gpt-oss:20b "..."`. The name of the entry is sent to the server as the name
of the model. To use an entry without `--model`, put `"default": "gpt-oss:20b"` next to `"models"`.
`api_key_env` names an environment variable that holds a key, if the server needs one.
`input_per_mtok` and `output_per_mtok` are its prices per million tokens; without them a run costs
nothing and the cost cap never acts. `compaction_buffer` is how many tokens to keep free before the
conversation is compacted.

The default model's entry has `refusal_fallback` on: if the model declines a request, the vendor's
service may answer with another model.

Edits need an exact, unique match. Weaker models often get the whitespace wrong; add
`"edit_match": "fuzzy"` to a model's entry to let `search_replace` ignore whitespace when an exact
search finds nothing. The match must still be unique, and the new lines take the file's indentation.

## Skills

A skill is a directory with a `SKILL.md` whose front matter has a `name` and a `description`. Only
names and descriptions are in the prompt; the model loads a body with `load_skill` when a task calls
for it. Skills in `~/.config/h2609/skills/` are trusted. Skills in a project's `.h2609/skills/` are
not offered until you trust that directory:

```
h2609 --skills-list
h2609 --skills-trust .h2609/skills
```

A trusted skill is scanned before it is offered: for hidden text, instructions to ignore other
instructions or keep something from you, programs fetched and run, credential paths, links out of
the skill, and files that cannot be read as text. A skill with a finding is quarantined.
`--skills-list` names the file, line and reason. Read it, and if it is fine, release it:

```
h2609 --skills-release NAME
```

A release ends when any file of the skill changes, except Finder's `.DS_Store` files and files in a
linked directory outside the skill. The rules are data in
[`h2609/skill_rules.toml`](../h2609/skill_rules.toml). The scan finds known signs; it does not show
that a skill is safe.

## MCP servers

Outside services are reached through MCP servers listed in `~/.config/h2609/mcp.json`:

```json
{"servers": {"tickets": {"command": ["python3", "/path/to/server.py"], "env": {"API_TOKEN": "..."}}}}
```

A server's tools appear as `mcp__tickets__<tool>`. No default rule allows them: in default mode each
call is asked about, and a rule in `policy.toml` can allow one by name. Server processes run with
your privileges, outside the sandbox. Only the standard input and output transport is supported.

## Memory

The model can propose a durable fact with the `propose_memory` tool. A proposal waits in a review
file and is not part of any session. `h2609 --memory-list` shows the proposals; `--memory-accept ID`
adds one to the repository's `AGENTS.md`, or to its `CLAUDE.md` if that is the only one, and
`--memory-reject ID` discards it.

## Context files

The harness puts `AGENTS.md` and `CLAUDE.md` into the prompt: those in `~/.config/h2609/`, in the
root of the repository and in the directories from there to the one it was started in. The model
gets those of another directory when a file tool first touches a file there.

## Editors

`h2609 --acp` serves the Agent Client Protocol on standard input and output. A client opens a
session for a directory and sends prompts; the server reports the answer and each tool call, and
asks the client for permission wherever default mode would ask at the terminal.

In Zed, in `settings.json`:

```json
{"agent_servers": {"h2609": {"type": "custom", "command": "h2609", "args": ["--acp"]}}}
```

Zed is the one editor it has been tried in ([testing](testing.md#a-session-in-an-editor)).
