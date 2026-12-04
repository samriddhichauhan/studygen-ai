# StudyGen

StudyGen is an AI-powered PDF study assistant. Upload a PDF and StudyGen extracts its text, writes a bullet-point summary, and lets you ask questions about the document. All AI runs locally through [Ollama](https://ollama.com); no data leaves your machine.

## How it works

```
React frontend (Vite, :5173)  ──►  FastAPI backend (:8000)  ──►  Ollama (:11434, model "phi")
 Home / Upload / Dashboard          /upload-pdf  /ask              local LLM
```

- **Frontend** (`src/`): React 19, React Router, Tailwind CSS.
- **Backend** (`backend/main.py`): FastAPI. Reads PDFs in memory with `pypdf` and sends prompts to Ollama.
- **AI**: Ollama running the `phi` model (configurable).

## Requirements

- Node.js 18+ and npm
- Python 3.10+
- [Ollama](https://ollama.com/download)

## Installation

```bash
# 1. Frontend dependencies (from the project root)
npm install

# 2. Backend dependencies
cd backend
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate
pip install -r requirements.txt
cd ..

# 3. The AI model
ollama pull phi
```

## Running

Start the three services, each in its own terminal:

```bash
# Terminal 1: Ollama (skip if the Ollama app is already running)
ollama serve

# Terminal 2: backend (with the venv activated)
cd backend
uvicorn main:app --reload --port 8000

# Terminal 3: frontend
npm run dev
```

Open http://localhost:5173.

Check the backend with `curl http://localhost:8000/`, which should return `{"message":"StudyGen Backend Running 🚀"}`. Interactive API docs are at http://localhost:8000/docs.

## Configuration

### Frontend

Copy `.env.example` to `.env` to change where the frontend looks for the backend:

| Variable | Default | Purpose |
| --- | --- | --- |
| `VITE_API_URL` | `http://localhost:8000` | Backend base URL |

Restart `npm run dev` after changing `.env`.

### Backend (environment variables)

| Variable | Default | Purpose |
| --- | --- | --- |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama server |
| `OLLAMA_MODEL` | `phi` | Model used for summaries and chat |
| `OLLAMA_CONNECT_TIMEOUT` | `5` | Seconds to wait to connect to Ollama |
| `OLLAMA_READ_TIMEOUT` | `120` | Seconds to wait for the model's answer |
| `MAX_UPLOAD_MB` | `20` | Largest PDF accepted |
| `FRONTEND_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed CORS origins, comma-separated |

## API

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| GET | `/` | none | Health message |
| POST | `/upload-pdf` | multipart `file` (PDF) | `filename`, `extracted_text`, `summary`, `summary_error` |
| POST | `/ask` | JSON `{ "context", "question" }` | `answer` |

Errors come back with a proper HTTP status and a `{"detail": "..."}` message: `400` bad input, `413` file too large, `503` Ollama not running or model missing, `504` model timed out. If the summary fails during upload, the text is still returned and `summary_error` explains why.

## Scripts

| Command | What it does |
| --- | --- |
| `npm run dev` | Start the frontend dev server |
| `npm run build` | Production build into `dist/` |
| `npm run preview` | Serve the production build |
| `npm run lint` | Run ESLint |

## Troubleshooting

- **"Cannot reach the StudyGen server"**: the backend isn't running, or `VITE_API_URL` points to the wrong place.
- **"The AI service (Ollama) is not reachable"**: run `ollama serve`.
- **"The AI model 'phi' is not installed"**: run `ollama pull phi`.
- **Answers are slow**: small models on a CPU can take 30 seconds or more. Raise `OLLAMA_READ_TIMEOUT` if requests time out.
