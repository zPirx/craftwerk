### Dev-Center (Alpha v0.0.1)

Dev-Center is a local-first development workspace built around an embedded AI agent.

---

### Project Evolution & Philosophy

Dev-Center started as a utility to make "vibe coding" less tedious. It automated the process of gathering files, directories, and code context to paste into web AIs like Claude or ChatGPT.

As it evolved, Dev-Center grew into a full workspace focused on keeping the AI's actions transparent. Instead of hiding the agent's work behind a simple chat window, Dev-Center shows you exactly what it's reading, searching, and executing at any given time.

To keep things moving, the platform handles operations in parallel. If the AI suggests multiple file changes or wants to run shell commands, the main interface doesn't lock up. Instead, changes gather in a queue so you can review, tweak, and approve them in sensible batches without breaking your flow.

### Key Features

* **Diff Panel:** A visual comparison workspace that displays proposed file changes as interactive side-by-side diffs. Review, modify, approve, or reject changes individually or in bulk batches.
* **Split-Stream Terminals:** Isolated multi-pane output streams that categorize AI responses, background task logs, system diagnostics, and live development servers into distinct, scrollable panels.
* **Approval Queue:** An asynchronous action buffer for operations requiring human oversight (e.g., shell execution, file deletions). Actions pause safely until you explicitly authorize them.
* **Context Presets & Exports:** Curated codebase slices defined via file paths or glob patterns. Load presets to prime the AI's context window, or export as portable text/zip bundles for external LLM platforms.
* **System Status LED:** A compact header indicator providing real-time connectivity status for local LLM endpoints, build tools, Docker services, and custom integrations.
* **Docker Sandboxing:** Secure, ephemeral execution containers that allow the AI to run untrusted code, compile projects, or execute tests in complete isolation from your host environment.
* **Markdown Skills:** Persistent, human-readable workflow recipes stored in `.dev_center/skills/`. Define custom agent behaviors, coding standards, or procedural checklists that the AI follows autonomously.
---

## Installation

Dev-Center requires Python 3.9 or higher. We recommend setting up a virtual environment before installing.

```bash
git clone <your-repo-url> dev-center
cd dev-center
python -m venv venv

# On Linux/macOS:
source venv/bin/activate
# On Windows:
venv\Scripts\activate
```

### Method A: Install as a Package (Recommended)
This method uses `pyproject.toml` to install Dev-Center and registers the `dev-center` command-line executable.

```bash
pip install -e .
dev-center
```

### Method B: Install Requirements Only
This method installs the required libraries directly. You will launch the application using the entry script.

```bash
pip install -r requirements.txt
python run.py
```

---

## LLM Server Configuration

Dev-Center does not bundle model weights. It acts as a client for an OpenAI-compatible server endpoint.

1. Launch Dev-Center and navigate to **Settings > LLM Server**.
2. Dev-Center parses model configurations from `~/.config/dev_center/models/`. On first launch, the model dropdown will be empty.
3. Click **Save As** to generate a new model profile.
4. Click **open in editor** to modify the generated YAML file. You must configure your local server's launch command, host IP (typically `127.0.0.1`), and port (typically `8080`).
5. Use the **Start / Stop Server** UI controls to manage the local AI process.

---

## Agent Modes

Autonomy constraints are enforced at the tool-registry layer based on the active mode:

* **Review:** The agent has full access to the toolset, but file modifications require explicit user approval via the Diff Panel.
* **Agent:** Full autonomy. The agent reads, writes, and executes code continuously until the task resolves or a hard limit is reached.
* **Ask:** Read-only mode. The agent may use filesystem scanning and file reading tools, but all write and execute tools are disabled.
* **Plan:** The agent is restricted to generating structured markdown plans. Code block generation is permitted, but direct file implementation is blocked.

---

## Project Onboarding

When initializing a new project in Dev-Center, execute the Onboarding phases via the Project Picker interface. This routine allows the AI to map the repository and generate the required metadata for efficient navigation.

1. **Phase 0 (Pre-Flight):** A read-only environment check. The agent scans the root directory and manifest files to identify the tech stack and confirm the directory structure.
2. **Phase 1 (Project Map):** The agent generates `.dev_center/architect_instructions.md`. This maps top-level structures and defines project-specific conventions.
3. **Phase 2 (Knowledge Base):** The agent analyzes individual subsystems and generates `README_<topic>.md` files in `.dev_center/knowledge/`.
4. **Phase 3 (Context Presets):** The agent generates `.dev_center/context/*.json` files. These map logical subsystems (e.g., "Database Models") to file paths and regex patterns for quick loading.

---

## Directory Structure & State

Dev-Center enforces strict separation between global application preferences and project-specific state.

### Global State (`~/.config/dev_center/`)
* `models/` - YAML definitions for LLM server instances.
* `logs/` - Chat transcripts and application logs.
* `layout.ini` - Serialized Qt window geometry and dock states.
* `projects.json` - Pointer file for recently opened project paths.

### Project State (`<project_root>/.dev_center/`)
* `architect_instructions.md` - Primary context anchor detailing project layout.
* `context/` - Saved Context Presets (JSON format).
* `knowledge/` - Agent-generated architectural documentation.
* `skills/` - Custom markdown-based execution recipes.
* `edit_history.db` - SQLite ledger of all file mutations executed by the agent.

---

## Note to the Dev-Center Agent (Onboarding)

If you are the Dev-Center Agent reading this file during Phase 0 (Pre-flight):

Acknowledge that this repository contains the Dev-Center desktop application, built using Python and PySide6. 

Proceed with the standard 4-phase onboarding sequence to index this repository:
1. **Phase 0 (Pre-Flight):** You are currently executing this phase. Confirm this is a Python/PySide6 environment.
2. **Phase 1 (Project Map):** Execute the `onboard-map` skill. Map the `src/dev_center/` directory. Note that the frontend UI components reside in `ui_qt/` and the autonomous agent logic resides in `core/`.
3. **Phase 2 (Knowledge Base):** Execute the `onboard-knowledge` skill. Document `ArchitectService`, `ToolRegistry`, and the `components.py` UI structure.
4. **Phase 3 (Context Presets):** Execute the `onboard-presets` skill. Define JSON presets that logically separate UI components from core agent logic.
