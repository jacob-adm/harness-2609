# Contact log

A command-line program for someone who is looking for work and needs three job contacts a week. It
records each contact and shows how many the week has.

## Rules

- The program is one file, `contacts.py`. It needs Python 3.11 or later and nothing else.
- It keeps its data in `contacts.csv` in the same folder as `contacts.py`, whatever folder it is
  started from. Copying the folder to another computer takes everything along.
- `contacts.csv` is UTF-8 with the header line `date,company,how,note` and one row for each contact,
  in the order they were added. Values with commas, quotes or line breaks are quoted as usual in CSV.
- A week runs from Sunday to Saturday. The goal is 3 contacts a week.
- Dates are written `YYYY-MM-DD`, in the output too.
- Without a `contacts.csv` there are no contacts. Only `add` creates the file.

## Commands

### `python3 contacts.py add COMPANY HOW [--date DATE] [--note TEXT]`

Adds a contact. `HOW` is free text such as `email` or `interview`. Without `--date` it is today.
Without `--note` the note is empty. It prints one line:

```
Added 2026-03-04 Harbor Books
```

Spaces around `COMPANY` and `HOW` are removed. If either is then empty, or the date is not a real date
in the form `YYYY-MM-DD`, the program prints a message to standard error, exits with status 2 and
leaves `contacts.csv` as it was.

### `python3 contacts.py week [--date DATE]`

Shows the week that contains the date, or today. Contacts are sorted by date. Those with the same date
stay in the order they were added. The fields are separated by two spaces. Notes are not shown.

```
Week 2026-03-01 to 2026-03-07
2026-03-02  Northwind Bakery  email
2026-03-04  Harbor Books  interview
2 of 3, 1 to go
```

The last line of a week with 3 or more contacts ends in `done`, for example `4 of 3, done`. A week
without contacts shows the first line and `0 of 3, 3 to go`. A wrong date is handled as in `add`.

### `python3 contacts.py weeks`

Shows every week that has a contact, newest first:

```
2026-03-01 to 2026-03-07  2 of 3
2026-02-22 to 2026-02-28  3 of 3
```

Without contacts it prints `No contacts yet`.

All commands exit with status 0 when they succeed.
