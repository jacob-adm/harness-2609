# Contributing

## Tests

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python -m unittest discover tests
```

The suite takes about two minutes. It runs the real command line, sandbox, editor protocol and MCP
client against scripted models and local servers. It uses no model provider and no key. On Linux the
sandbox tests need Bubblewrap and are skipped without it. The suite also checks that the options,
links and examples in the documents are right.

To check the source package in a new environment:

```sh
scripts/check_sdist.sh
```

[Testing](docs/testing.md) describes the live scenarios with a real model. They are not part of the
suite.

## Contributing

Changes reach `main` only through pull requests.

1. Fork the repository and create a branch.
2. Make the change with a test that fails without it, then run the suite.
3. Open a pull request against `main`. CI runs the suite and the source package check on Ubuntu with
   Python 3.11 and 3.14, on ARM64 Ubuntu with 3.13, and on macOS with 3.13. Pull requests are merged with a merge commit.

What to keep in mind:

- The harness follows [the paper's recommendations](docs/paper-section16.md). A change in behaviour
  also changes its row in [the requirements](docs/requirements.md), and a deviation is stated there.
- A new built-in tool needs a recorded failure that it would have prevented (REQ-05).
- Rules, models and limits are data files, not code.
- A test name carries the number of its requirement, such as `test_req20_...`.
- A limit that remains is stated in [Limitations and security](docs/limitations-and-security.md).

## Pictures

`scripts/screenshots.py` makes the terminal pictures from a real run with a scripted model.
`scripts/diagrams.py` draws the files in `docs/diagrams`; it needs Chrome and the network.
