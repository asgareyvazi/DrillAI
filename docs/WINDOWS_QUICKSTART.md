# DrillAI on Windows

Single-user, local-first install. Documents stay on this machine unless cloud is explicitly enabled.

## 1. Requirements

| Item | Requirement | Why |
|---|---|---|
| OS | Windows 10/11, 64-bit | Target platform |
| RAM | 16 GB | A 7B Q4 model needs about 5-6 GB while answering |
| GPU | Not required | CPU inference is supported; answers are slower |
| Disk | About 15 GB free | Model weights, Python environment, document index |
| Python | 3.11 or newer, 64-bit, on PATH | Backend runtime |
| Node.js | 20 LTS | Builds the web interface |
| Ollama | Latest from ollama.com | Runs the local model |

## 2. Install

Open PowerShell in the repository folder:

```
powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1
```

The installer creates `.venv`, installs the backend, builds the UI, copies `.env.assistant.example`
to `.env.assistant`, downloads `qwen2.5:7b-instruct-q4_K_M` through Ollama, verifies that the app
imports, and creates a Start Menu shortcut. The model download is several GB and runs once.

## 3. Run

Start DrillAI from the Start Menu, or:

```
powershell -ExecutionPolicy Bypass -File scripts\windows\start.ps1
```

The browser opens `http://127.0.0.1:8765/assistant`. Close the PowerShell window to stop DrillAI.

## 4. First use

1. Add a searchable PDF, DOCX, TXT, MD or XLSX document in the left panel.
2. Tick one or more documents to restrict the search, or leave all unticked to search everything.
3. Ask a question in English. Answers stream in with `[1]`, `[2]` markers; click a marker to open the
   exact excerpt and page it came from.
4. Use the right panel to run a deterministic engine when you need a calculated number.

## 5. Expected behaviour

| Situation | What DrillAI does |
|---|---|
| Evidence is missing | Returns the refusal sentence instead of guessing |
| Model answers without valid citations | The answer is replaced by the refusal sentence |
| Engineering number requested | Comes from a cited source or a deterministic engine, never from the model |
| Scanned image-only PDF | Rejected with a clear message; OCR is not enabled in this version |
| Cloud checkbox ticked but cloud not configured | HTTP 403 with a clear message; nothing leaves the machine |

## 6. Speed

On 16 GB RAM without a discrete GPU, a 7B Q4 model typically produces a few tokens per second, so a
long answer can take one to two minutes. The progress line shows that retrieval has finished and the
model is working. To trade quality for speed, set a smaller model in `.env.assistant`, for example a
3B instruct build, then restart.

## 7. Configuration

Edit `.env.assistant` (see `.env.assistant.example` for every field). Common changes:

```
DRILLAI_ASSISTANT_MODEL=qwen2.5:7b-instruct-q4_K_M
DRILLAI_ASSISTANT_RETRIEVAL_TOP_K=8
DRILLAI_ASSISTANT_TIMEOUT_SECONDS=300
```

To allow an external model, set `DRILLAI_ASSISTANT_CLOUD_ENABLED=true` and fill the three cloud
fields. Even then, every single question still requires the cloud checkbox in the UI.

## 8. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `python was not found` | Install 64-bit Python 3.11 and tick Add to PATH, then reopen PowerShell |
| `Ollama is required` | Install Ollama from ollama.com and rerun the installer |
| `Ollama did not become ready` | Start `ollama serve` manually and check port 11434 |
| `npm was not found` | Install Node.js 20 LTS and rerun the installer |
| Page loads but shows Connecting | The backend stopped; check the PowerShell window for the error |
| Port 8765 already in use | Change `DRILLAI_ASSISTANT_PORT` in `.env.assistant` |

## 9. Data location

Documents, extracted text, the search index and conversations are stored in
`.data/assistant/library.sqlite3` under the repository folder. Deleting that file resets DrillAI.
Back it up like any other project file.
