# CallLens

**Multi-tenant call center transcription and quality assurance** — graduation design project (COMP4912), Işık University, Computer Engineering.

CallLens lets reviewers upload two-speaker customer-service calls (MP3/WAV), runs speech processing and AI-assisted rubric scoring, and exposes dashboards for representatives, performance, and optional CSAT feedback. Scoring rules and tenant isolation are enforced on the backend; the UI displays results but does not recompute scores.

## Features

- **Speech-to-text:** Primary Groq `whisper-large-v3` with local `mlx-whisper` fallback on Apple Silicon.
- **Speaker diarization:** `pyannote.audio` 3.1 (MPS when available, CPU fallback).
- **AI-assisted QA:** Structured evaluation and transcript refinement via Google Gemini models.
- **Multi-tenant data:** Firebase Authentication and Cloud Firestore with strict company isolation (`companyId` resolved server-side from the ID token).
- **Representatives & calls:** Upload, list, detail, role review, manual answer overrides, and deletion with confirmation.
- **Performance & coaching:** Representative trends, structured coaching plans (`coachingPlan`, `planVersion`), and calibration-style processing metrics.
- **CSAT:** Public satisfaction capture at `/csat/:token` without exposing full call content.
- **Score visibility:** Provisional vs final evaluation states; original AI scores remain visible after manual edits where applicable.

## Technology stack

| Layer | Choices |
|--------|---------|
| Backend | Python 3.12, FastAPI, Firebase Admin SDK |
| Frontend | React 19, Vite, Tailwind CSS |
| Auth & database | Firebase Auth, Firestore (client uses Auth only; data via API) |
| Audio | Local files under `backend/storage/audio/{companyId}/` (documented deviation from cloud object storage for the prototype) |

Protected API routes require `Authorization: Bearer <Firebase ID token>`. The React app does not talk to Firestore or raw audio URLs directly.

## Setup and run

### Prerequisites

- macOS (developed on Apple Silicon, 8 GB RAM class hardware)
- Node.js and npm
- Python 3.12
- Firebase project with Email/Password sign-in and a service account JSON (not committed)
- API keys as listed in the env examples (Gemini, optional Groq/Hugging Face for speech stack)

### Backend

```bash
cd backend
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env: FIREBASE_SERVICE_ACCOUNT_PATH, GEMINI_API_KEY, HF_TOKEN, etc.
# Place service account at backend/serviceAccountKey.json (gitignored)
python seed.py          # optional: demo companies and reviewers in Firestore
uvicorn main:app --host 127.0.0.1 --port 8000 \
  --reload --reload-dir api --reload-dir core --reload-dir services \
  --reload-dir workers --reload-dir repositories --reload-dir schemas
```

For local development you can also use `scripts/dev-up.sh` (starts backend and frontend together). Avoid reloading the entire backend tree if files are written under `storage/`.

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local
# Edit .env.local: VITE_FIREBASE_* and VITE_API_BASE_URL (e.g. http://127.0.0.1:8000)
npm run dev
```

Open the URL shown by Vite (default `http://127.0.0.1:5173`). Use the seeded reviewer accounts configured in your Firebase project.

## Tests

**Backend** (from `backend/` with the virtual environment active):

```bash
./venv/bin/pytest
```

**Frontend** (from `frontend/`):

```bash
npm test
```

Frontend tests use the Node.js built-in test runner over selected unit modules (`present`, filters, export helpers, etc.).

## Documentation (`docs/`)

| File | Description |
|------|-------------|
| `RAD_21COMP1009_19COMP1039.pdf` | Requirements analysis document (RAD). |
| `SDD_21COMP1009_19COMP1039.pdf` | Software design document (SDD). |
| `CallLens_Screens_CompanyA.pdf` | UI screenshots — tenant A demo data. |
| `CallLens_Screens_CompanyB.pdf` | UI screenshots — tenant B demo data. |

Source PNG sets under `docs/screenshots/` are gitignored; only the PDF exports above are versioned.

## Developers

- **Volkan Gökaygur**
- **Erhan Yılgın**

Işık University — Faculty of Engineering, Computer Engineering (COMP4912).

## License

Academic prototype for course submission. Not positioned as production-hardened or KVKK-certified software.