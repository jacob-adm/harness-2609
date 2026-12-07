# Symbol search test

Recommendation 8 of the paper names tree-sitter symbol extraction among the tools for finding code.
Recommendation 3 says to add a tool only in response to an observed failure. This test asked
whether the four built-in tools fail at finding symbols, and whether a tree-sitter tool repairs it.

## Method

- Model: gpt-oss:20b on a local Ollama server, 32,000-token window, 25 turns, bypass mode, sandbox on.
- Code: copies of the `asyncio` and `email` packages of CPython 3.12.
- Six questions, three rounds each. Three ask for every definition of a name (path and line). Three
  ask for every function that calls a name (path and qualified name).
- The right answers come from Python's `ast` module. A run is right only if its list is exactly right.
- The script is [evidence/symbol_search.py](evidence/symbol_search.py); the result of each run is in
  [evidence/symbol_search.json](evidence/symbol_search.json).

## Results

| Run | Tools | Definitions right | Callers right |
|---|---|---|---|
| 1 | Four built-in tools | 7 of 9 | 1 of 9 |
| 2 | The same, after a fix to the harness | 8 of 9 | 0 of 9 |
| 3 | The four and the prototype, after a second fix | 7 of 9 | 3 of 9 |

Run 1 lost six runs to a fault in the harness: a tool call the model server could not parse ended
the run. That was fixed before run 2. Run 2 showed that an empty final message was accepted as an
answer. That was fixed before run 3.

## Decision

Two rules were used, each set before the runs it judged.

1. Before run 1: build the tool if at least 3 of 18 complete answers are wrong because of how text
   search found or attributed symbols. Run 1 had one such answer and run 2 had none. Not met.
2. The first rule left out runs that gave no usable answer, which is how most caller questions
   failed. After run 2, and knowing its results, a prototype was allowed under a second rule: keep it
   if at least 6 of 9 caller questions and at least 7 of 9 definition questions are right. Run 3 had
   3 and 7. Not met, so the prototype was dropped.

The prototype itself was accurate. It agreed with `ast` on 859 of the 860 function names in the two
packages, and the other had more calls than its listing limit. The model used it in all 9
definition runs, but in only 2 of the 9 caller runs, and neither was right. The three caller answers that were right did not use it.

## Limits

- The repository holds the results but not the answers themselves, the prototype or its comparison with
  `ast`. The count of one wrong answer in run 1 and none in run 2, and the 859 of 860, cannot be checked
  from it.
- One small open model. A stronger model may use such a tool well, or may not need it.
- Nine runs per cell. The difference between 0, 1 and 3 right is too small to read as a trend.
- Run 3 differs from run 2 in two ways, the second fix and the prototype.
- Python only. The prototype also read TypeScript, which was not part of the questions.
- Finding callers remains weak with this model. The test shows that this tool did not repair it, not
  that nothing would.
