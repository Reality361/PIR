# PIR 0.8.8 · Workspace guide

Launch **Start.cmd** for the web workspace or **Dialog-Codex.cmd** from a project directory for a continuous coding session. All PIR controls use English. Your documents, project names, existing memories and conversation language remain yours.

## Install on Windows

1. Download the PIR release ZIP, or use **Code > Download ZIP** on GitHub. Extract all files.
2. In PowerShell, open the extracted folder and run the installer. The default destination is **C:\PIR**.

   ~~~powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1
   ~~~

3. Run **C:\PIR\Start.cmd** for the web workspace. Install Ollama and run **C:\PIR\Router-Model.cmd** for local difficulty routing. Install and sign in to Codex CLI to use **C:\PIR\Dialog-Codex.cmd** from a project directory.

PIR needs Python 3.10 or later with SQLite FTS5. If a compatible runtime is unavailable, the launcher offers to download one. The default installation stores your library in C:\PIR\data and Ollama models in C:\PIR\models.

The installer is for fresh installations. Before upgrading an existing copy, exit PIR and back up the entire data directory. Keep personal databases, models and local settings out of release ZIPs and GitHub uploads.

## Choose how to answer

| Command | Purpose |
| --- | --- |
| `/find transaction isolation` | Locate exact passages and source positions. |
| `/recall editor` | Search your saved memories. |
| `/draft I prefer small changes with tests.` | Prepare a memory for review. |
| `/ask What decisions did we make about retries?` | Answer from retrieved sources with citations. |
| `/chat Explain exponential backoff.` | Ask a general question without searching the library. |

Select a project in **Search scope** to narrow retrieval. **Smart search** can combine memories and documents. **Sources first** requires evidence. Check citations against the original passages, especially when a document contains tables, formulas or hidden content. Import reads stored text and formula caches. Scanned pages require separate OCR.

## Set up models

- **Local answers** — Install Ollama and run **Model.cmd**. Keep the service running. In **Models & data**, click **Detect Ollama**, select a chat model and save.
- **Embeddings** — Use **Semantic.cmd** to prepare a model, select it and build missing vectors. Keyword search works without embeddings.
- **Codex routing** — Use **Router-Model.cmd** and **Router-Test.cmd**. Choose a dedicated model or follow the local answer model. Routing classifies the task locally. Codex still processes submitted tasks under its own account and pricing.
- **DeepSeek** — Set the base URL, model IDs, key, spending limits and review options. Prefer HTTPS. An explicitly approved private HTTP endpoint sends both credentials and content in plain text. Gateway fees can differ from estimates.
- **Codex in Router** — Choose the subscription engine, refresh models and inspect the suggested effort. A web request runs separately from your project thread. Use Dialog-Codex for continuous development.

The Ollama launchers share port 11439 and the models folder. If a compatible server is already running, reuse it. Stop the original server before launching another download setup.

**Router-Model.cmd** runs independently of **Start.cmd**. **Dialog-Codex.cmd**, **Auto-Codex.cmd** and **Automation.cmd** accept `--standalone` and select it automatically when the PIR library is unavailable. Standalone mode uses its own routing settings and bookmarks, skips PIR hooks and MCP access, and falls back to local rules when the routing model is unavailable. In this mode **Automation.cmd** runs the one-prompt Codex handoff. With a PIR library it opens the existing hook setup.

## Dialog-Codex

Enter inserts a new line. Type `/send` alone to submit the entire draft. Use `/cancel` to discard it, `/single` for immediate submission and `/multi` to restore multiline input. Ctrl+C requests interruption during generation.

| Command | Effect |
| --- | --- |
| `/preview TASK` | Check routing without sending the task to Codex. End with /send. |
| `/light`, `/standard`, `/deep`, `/ultra` | Prefix a task to choose a tier for one turn. |
| `/models`, `/models remote` | Inspect the merged catalog or request a configured provider catalog. |
| `/config`, `/provider` | Manage settings or inspect providers. Changing providers starts a separate session. |
| `/map standard MODEL_ID` | Pin a model, including a manual ID absent from the CLI catalog. Use auto to clear. |
| `/effort deep high` | Set a reasoning level supported by that model. |
| `/backup deep MODEL_ID` | Set a same-provider fallback. Verify it before relying on it. |
| `/test-models MODEL_ID` | Request a live test after confirmation. It may use credits. |
| `/save` | Save the current provider mappings, effort and fallback settings. |
| `/status`, `/permissions` | Inspect the session, working folder and approvals. |
| `/workspace` | Confirm a new session with write access in the displayed working directory. |
| `/new`, `/resume` | Start fresh or resume the last saved thread for this folder and provider. |
| `/threads`, `/threads next`, `/threads archived` | List conversations, show another page or list archived conversations in the active Codex profile. |
| `/switch ID` | Resume a conversation by ID and use its working folder. Use `/provider` first if it belongs to another provider profile. |
| `/attach PATHS`, `/paste` | Queue files by path or read copied files, paths or an image from the Windows clipboard. |
| `/attachments`, `/detach` | View or clear attachments for the current draft. |
| `/color`, `/help`, `/exit` | Toggle colors, list commands or quit. |

**Codex-Config.cmd** opens the setup wizard. For a custom provider, supply the Responses base URL and the environment variable name holding the key. Never paste a secret in a model ID or command. Manual entries do not guarantee provider access. Session token totals can include earlier turns and tool context.

Drag files onto the terminal and press Enter, or run `/paste` after copying files or taking a screenshot. Add a message and type `/send` to submit. Image attachments use Codex image input and require a model that supports images. Other files are passed as local paths and are read under the active Codex permissions.

## Memory and access

New questions, individual records and new folder limits default to L2. Bulk imports default to L3. Change these in **Models & data**. Existing records keep their levels. Review extracted memories before saving. For competing facts, check the topic and effective dates before replacing an older record.

**Connect-Codex.cmd** creates a project grant. Restart Codex, check `/mcp` and try `pir_status`. Use `pir_context` for short project context or `pir_recall` for memories. **Automation.cmd** links a trusted folder. Inspect both hooks with `/hooks`. Include `#no-pir` to skip automation for a turn. Pausing automation does not revoke an MCP grant.

Clients with proposal access can supply any `project` name to `pir_propose_memory`. Omit it to use the grant project. In **Codex → Memory inbox**, use **Save draft** to keep edits pending or **Approve and save** to add the memory to the library. Use **Memories** to filter by project, category, privacy or validity and to sort records. Click a record to edit it and use Ctrl+Enter to save. Ctrl+Enter in the inbox saves a draft.

In **Models & data → External clients → Manage access**, enable **Permanent memory changes** for a grant to let Codex list, read, create, update and delete L0–L2 memories across projects. Codex must report each actual change with the project, title, record ID and operation ID, and report failures accurately. View and undo operations in **Codex → Permanent memory changes**. Undo checks the current record before restoring it. If later Codex changes affected the same memory, undo them from newest to oldest. Disable permanent changes from the same access panel at any time.

L0–L2 can be visible to authorized clients. L2 requires separate approval for cloud answers in the Router. Enabled automation may send matching excerpts without asking on every turn. L3 is excluded from PIR cloud sharing and MCP reads. These controls do not limit independent access granted to Codex outside PIR.

## Data and recovery

- Answer history keeps up to 100 eligible answers locally. Turn it off or clear it in **Router**. Deleting a source does not clear history.
- For a complete local backup, stop PIR and copy the whole data folder, including dialog-profiles. Keep it private. Back up models separately if needed.
- A JSON export is for moving knowledge records. Restore into an empty library. It omits credentials, history, grants, revisions, vectors and routing corrections.
- If a browser session expires, reopen the current Start.cmd link. If a request stops unexpectedly, check history and provider usage before retrying.
- Run **Test.cmd** for offline checks. To troubleshoot a missing model, check the active provider and model ID before performing a paid test.
