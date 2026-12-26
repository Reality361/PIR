# PIR 0.8.9

PIR is a local-first AI workspace for Windows. Search your notes and memories, get answers with source references, and use a local model to choose how much reasoning Codex should spend on each coding task.

[Quick start](#quick-start) · [Workspace guide](PIR/README.md) · [Changelog](CHANGELOG.md)

![PIR Router workspace with search controls, project scope, and local model settings](docs/images/router-workspace.png)

## What you can do

| Feature | How it helps |
| --- | --- |
| **Search your own knowledge** | Import documents and spreadsheets, then search saved text or ask questions with source references. Keyword search works without an embedding model. |
| **Keep a memory across sessions** | Save project decisions and preferences, review Codex suggestions, and inspect or undo authorized memory changes. |
| **Route Codex tasks locally** | Use Ollama to classify task difficulty and choose a Codex model and reasoning level. Resume a conversation, switch threads, or attach files and images from the terminal. |

## Quick start

1. On GitHub, choose **Code → Download ZIP** and extract the archive.
2. Open PowerShell in the extracted repository folder and run the installer. It defaults to **C:\PIR**.

   ~~~powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1
   ~~~

3. Run **C:\PIR\Start.cmd** to open the web workspace. Try saving a sample note and finding it with `/find`.

PIR requires Python 3.10 or later with SQLite FTS5. The launcher can offer to download a compatible runtime. The installer expects a fresh destination. Back up the existing data directory before updating an installation.

## Use PIR with Codex

Install Ollama and run **C:\PIR\Router-Model.cmd** for local difficulty routing. After signing in to Codex CLI, run **C:\PIR\Dialog-Codex.cmd** from the folder you want to work in. Type your task and submit it with `/send`. [Dialog commands and configuration](PIR/README.md#dialog-codex)

![Dialog-Codex using a local Ollama model to choose the Deep tier and high reasoning effort](docs/images/dialog-codex-routing.png)

The local library lives in **C:\PIR\data**. Codex and other configured cloud providers process the requests you send them. Review memory access settings before connecting an external client. [Memory and access](PIR/README.md#memory-and-access)
