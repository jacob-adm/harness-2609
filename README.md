# harness-2609

A small coding agent harness that implements the 18 design recommendations of the paper
*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents* (arXiv:2609.00006),
with each recommendation traced to a requirement and a test.

**Status: early.** The loop, the four tools, context files and compaction exist and are tested
(12 of 34 requirements). Approval modes, policy rules, the sandbox, the action log and the other
requirements are not built: this version runs every command the model asks for, with no
confirmation. Use it only in a directory you can afford to lose.

```
pip install -e .
h2609 "The test in test_calc.py fails. Fix the bug and confirm the test passes."
```

Model calls go to the Anthropic API through its Python client, which finds an API key in the
environment or the sign-in of the `ant` command-line tool. The default model and its limits are
in `h2609/models.json`. Runs stop at 50 turns or a cost of 5.00 unless `--max-turns` or
`--max-cost` say otherwise.

- [Requirements](docs/requirements.md): one requirement and acceptance test per recommendation,
  with every deviation stated.
- [Side by side with two minimal harnesses](docs/comparison.md): what Mini-SWE-Agent and Pi
  already do, and what this project adds.

## Attribution

The recommendations are from:

> Paul Barbaste, Tristan Darrigol, Germain Vu, Tom Wiltberger. *Harness Engineering: Anatomy,
> Architecture, and Evolution of Coding Agents. A Source-Code Study of Eleven Systems.*
> [arXiv:2609.00006v1](https://arxiv.org/abs/2609.00006), July 2026.
> Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

This project paraphrases the recommendations and adapts the paper's Listing 3. It is an
independent implementation, not affiliated with or endorsed by the authors. Errors in reading the
paper are this project's own.
