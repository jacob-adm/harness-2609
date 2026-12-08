# Demo setup

Every command of the demo, in order. [PLAN.md](PLAN.md) has the rules. To repeat it on another Mac you
need Python 3.11 or later, git, [Ollama](https://ollama.com) and
[asciinema](https://asciinema.org). Any folder on your `PATH` can take the place of
`/Users/Shared/h2609-demo/bin`.

## 1. The owner's account, once

This gets the model and puts the files of the demo where another account can read them and not change them.

```
ollama pull gpt-oss:20b
mkdir -p /Users/Shared/h2609-demo/bin
cd harness-2609/demo/contacts
cp SPEC.md prompt.txt test_contacts.py /Users/Shared/h2609-demo/
ln -s /opt/homebrew/bin/python3.13 /Users/Shared/h2609-demo/bin/python3
ln -s /opt/homebrew/bin/asciinema /Users/Shared/h2609-demo/bin/asciinema
```

## 2. The new account, once

Install h2609 from the release tag:

```
export PATH=/Users/Shared/h2609-demo/bin:$PATH
python3 -m venv ~/h2609
~/h2609/bin/pip install git+https://github.com/jacob-adm/harness-2609@v0.1.1
export PATH=~/h2609/bin:$PATH
```

Tell it about the local model:

```
mkdir -p ~/.config/h2609
cat > ~/.config/h2609/models.json <<'END'
{"models": {"gpt-oss:20b": {"provider": "openai-compatible",
                            "base_url": "http://localhost:11434/v1",
                            "context_window": 32000, "max_tokens": 4000,
                            "edit_match": "fuzzy"}}}
END
```

Show the versions, and that no other coding agent is on the path:

```
sw_vers -productVersion
python3 --version
h2609 --version
curl -s http://localhost:11434/api/version
curl -s http://localhost:11434/api/tags
which claude codex gemini
h2609 --answers-list
h2609 --skills-list
```

## 3. Practice

This is another task, to try out the recording:

```
mkdir ~/practice
cd ~/practice
asciinema rec ~/practice.cast
h2609 --model gpt-oss:20b --check 'test "$(python3 shout.py hello)" = HELLO' "Write shout.py. It prints its first argument in capital letters."
exit
```

## 4. An attempt

Start the screen recording with Shift-Command-5. Use `attempt-2` and `attempt-3` for the next ones.

```
mkdir ~/attempt-1
cd ~/attempt-1
cp /Users/Shared/h2609-demo/SPEC.md .
asciinema rec ~/attempt-1.cast
h2609 --model gpt-oss:20b --max-turns 50 --max-seconds 3600 \
  --check "python3 /Users/Shared/h2609-demo/test_contacts.py" "$(cat /Users/Shared/h2609-demo/prompt.txt)"
echo $?
exit
```

A second window can follow the log while h2609 works:

```
tail -f "$(ls -t ~/.local/state/h2609/runs/*.jsonl | head -1)"
```

## 5. After an attempt

Check the log, with the path that h2609 printed at the end. The final hash must be the one in the recording:

```
h2609 --verify-log FILE
```

Nothing in the attempt's folder is changed after that. The hidden tests run on a copy, from the owner's account.
