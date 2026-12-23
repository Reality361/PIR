# PIR · Personal knowledge, memory and model routing

**0.8.8 · English interface · Windows x64 · Python 3.10+ · SQLite FTS5**

PIR gives you a searchable library on your computer and a terminal for routed Codex conversations. You can look up a decision without an AI service, ask a model to answer from selected passages, or choose a different Codex model for each turn of a coding session.

## Install or update

1. Install Python 3.10 or newer with SQLite FTS5 support. The core app uses the Python standard library. Ollama and Codex CLI are optional and installed separately.
2. Extract the entire package outside `D:\PIR`, for example to `D:\Downloads\PIR-English`. Close active PIR and Dialog-Codex sessions. Stop the workspace with Ctrl+C.
3. Run **Install.cmd** from the extracted folder. It checks the release files and installs to `D:\PIR`. An upgrade backs up recognized program files and the database. If it reports a local modification, keep the original and compare it with the release before proceeding.
4. Open **D:\PIR\Start.cmd**. Keep the terminal open and use its complete private link, including the part after `#`. A new launch creates a new key.

To run without installing, open **PIR/Start.cmd** in a separate extracted copy. That copy uses its own data folder. **Rollback.cmd** restores program files from the most recent backup for this update. It keeps the current database and models.

## Try it without a model

In **Router**, click **Save a preference**, review the draft and save it. Run `/recall conclusions` to find the record. In **Knowledge**, import the Markdown review note from the examples folder. Try `/find biweekly review` and look for the time **16:30**. You can enter questions and store documents in Chinese or English.

| Workspace | What you can do |
| --- | --- |
| Router | Choose an intent and engine, check sources, adjust reasoning effort and review answer history. |
| Knowledge | Import text, Markdown, DOCX, XLSX, PPTX, CSV or TSV. Review extracted text and select sheets before saving. |
| Memory | Review candidates, resolve overlaps, track effective dates and inspect revisions. |
| Codex | Preview the task tier locally, review proposals and manage folder bindings. |
| Models & data | Configure Ollama, embeddings, DeepSeek, privacy defaults, MCP access and backups. |

Use **Sources first** for questions that require evidence. PIR stops when it finds none. Use `/chat` for a general answer without retrieval. **Review request** shows the outgoing payload before confirmation.

## Code in a terminal

Install and sign in to Codex CLI. Open PowerShell in a trusted project folder and run

```powershell
Set-Location D:\Dev\PIR-Test
D:\PIR\Dialog-Codex.cmd
```

Type `/help` to see commands. With an empty draft, use `/config` to inspect provider settings and `/models` to refresh the catalog. Try a preview first.

```text
/preview Add a test for duplicate orders.
/send
```

Automatic routing needs a working local router. Run **Router-Model.cmd** to configure one. With routing off, use an explicit tier such as `/standard`. The web Router and Dialog-Codex can use different accounts and catalogs. Check the provider before sending.

## Keep private data out of Git

The database at `D:\PIR\data\pir.sqlite3`, local history and JSON exports contain readable personal data. Never commit your running installation, data, profiles, grants, models, backups or credentials. Use a separate source checkout. L3 records stay local in PIR. Clients with permission to read L0–L2 records can pass them to a model. Active memory can attach excerpts to tasks automatically.

## Developer checks

Run **Full-Test.cmd** from the release root for the offline suite. From the repository root, the following commands run the Python suite and, in a source checkout with Node.js 20+, the web client integration test.

```powershell
python -I -B -X utf8 PIR/app.py --test
python -B qa/check_ui.py
```

After editing application files, regenerate the installer manifest with `python qa/manifest.py` in a clean source checkout. The Windows distribution excludes development-only QA scripts.

See the [workspace guide](PIR/README.md) for privacy, model setup and troubleshooting.
