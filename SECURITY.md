# Security

`h2609` runs commands that a language model writes. By default it asks before each one, runs it in
the operating system's sandbox and logs it. The model provider receives what the model reads.
[Limitations and security](docs/limitations-and-security.md) says what each control covers and what
it does not. The controls have been tested by AI agents and not by a person.

These are known and stated there, so they need no report: floor rules that can be evaded in bypass
mode, and whatever a command can do with `--no-sandbox`.

Please do report a way to do one of these with the default settings:

- run a command without a question that was not allowed by an answer or a rule,
- write outside the work tree, read a listed credential path or use the network from the sandbox,
- change the rules, the kept answers or the log from a task or a repository.

## Reporting a vulnerability

Please report security problems privately, through GitHub's "Report a vulnerability" button on the
repository's Security tab. Please do not open a public issue. You can expect a reply within a week.
