<p align="center">
  <img src="https://img.shields.io/badge/🏥-DischargeSaathi-0D9488?style=for-the-badge&labelColor=1a1a2e&logo=data:image/svg+xml;base64," alt="DischargeSaathi" />
</p>

<h1 align="center">DischargeSaathi</h1>
<h3 align="center"><em>Voice-First Post-Hospital Medication & Safety Guardian for Bharat</em></h3>

<p align="center">
  <strong>"Because recovery doesn't stop at discharge."</strong>
</p>

<p align="center">
  <a href="https://discharge-saathi.vercel.app">🌐 Live App</a> •
  <a href="https://discharge-saathi-nh7m.onrender.com/docs">📡 API Docs</a> •
  <a href="#demo-scenarios">🎬 Demo</a> •
  <a href="#team">👥 Team</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Hackathon-India%20Runs%20on%20Voice-teal?style=flat-square" />
  <img src="https://img.shields.io/badge/Track-02%20Healthcare%20%7C%2005%20Everyday%20Access-blue?style=flat-square" />
  <img src="https://img.shields.io/badge/Built%20With-Wispr%20Flow-purple?style=flat-square" />
  <img src="https://img.shields.io/badge/Tests-108%20Passing-brightgreen?style=flat-square" />
  <img src="https://img.shields.io/badge/Hallucination-0%25-red?style=flat-square" />
</p>

---

## 🧠 What Is DischargeSaathi?

Ramesh Sharma is 68. Three weeks after angioplasty, he's home with a crumpled English discharge sheet and four lookalike pill strips. At 2:55 PM, he reaches for his morning BP pill again — he already took it at 8:10 AM but can't remember. His son works in Bengaluru. If Ramesh double-doses, his blood pressure could crash.

**DischargeSaathi is a zero-keyboard, multilingual voice & camera companion** that converts dense English discharge papers and lookalike medicine strips into spoken safety verdicts — in Hindi, Urdu, Hinglish, or English — backed by a **100% deterministic zero-hallucination clinical safety engine**.

> Other healthcare apps help patients *before* they visit a clinic.
> **DischargeSaathi begins the moment they leave the hospital.**

### 🔗 Try It Now

👉 **[discharge-saathi.vercel.app](https://discharge-saathi.vercel.app)** — No login. No install. Works on any phone browser.

---

## 🏆 Hackathon Context

| | |
|---|---|
| **Hackathon** | [India Runs on Voice](https://indiarunsonvoice.com) — **Scaler × Wispr Flow 2026** |
| **Track** | `02 Healthcare` + `05 Everyday Access` |
| **Round** | Round 2 — The Build (Nov 27–30, 2026) |
| **Team** | **Mir Mehran** & **Ahtisham Qayoom** |

---

## 🎙️ Built With Wispr Flow

This entire project — every line of backend Python, every React component, every test, and this README — was **dictated and engineered hands-free using [Wispr Flow](https://wisprflow.com)**.

**How we used Wispr Flow throughout the build:**

- **Backend Architecture:** All FastAPI routes, SQLModel schemas, the deterministic safety engine, multi-tier STT/TTS/Vision service chains, and the PII scrubber were dictated via Wispr Flow — speaking complex Python logic, medical terminology (`Telma-H 40mg`, `OD/BD/TDS`, `SpO₂ thresholds`), and Hinglish lexicon entries naturally by voice.
- **Frontend Development:** React + TypeScript components — the split-screen judge shell, zero-keyboard voice console, pill camera modal, waveform visualizer, WhatsApp share card, and emergency SOS bar — all dictated through Wispr Flow.
- **Test Suite:** 75 backend `pytest` tests and 33 frontend `vitest` tests, covering dose lockout edge cases, cross-midnight IST windows, PII scrubbing, and 6 end-to-end judge scenarios — spoken into existence with Wispr Flow.
- **Documentation & Prompts:** This README, the pitch deck source document, Obsidian project specs, and all commit messages were voice-drafted using Wispr Flow.

> Wispr Flow's ability to handle code-switching between English technical terms and Indian medical vocabulary (drug names, dosing shorthand, Devanagari/Urdu script) made it the perfect companion for building a multilingual healthcare product.

---

## 🔥 The Problem

| Problem | Impact |
|---|---|
| **~89% of Indians don't speak English** (Census 2011) | Text-based health apps fail elderly patients |
| **Cryptic discharge sheets** (`OD`, `BD`, `1-0-1`, `AC/PC`) | Seniors can't understand their own prescriptions |
| **Lookalike pill strips** | Parents call tablets by color (*"neeli goli"*) and risk **deadly double-dosing** |
| **Complex home device thresholds** | `3 LPM if SpO₂ < 92%` sits unread on paper during 3 AM emergencies |
| **Noisy Hinglish breaks voice AI** | Best ASR models hit **28–34% WER** on Indian phone speech |
| **Raw LLMs hallucinate dosages** | No tolerance for guessing in drug safety |

---

## ✅ Our Solution

### AI Extracts Intent. Deterministic Rules Protect Lives.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    DischargeSaathi Safety Pipeline                      │
│                                                                         │
│  🎤 Ear (STT)        →  🧠 Brain (NLU)      →  ❤️ Heart (Safety)      │
│  Sarvam → Groq →        Groq → Gemini →         ZERO LLM              │
│  Gemini Flash            OpenRouter →             ZERO Network          │
│                          Local Deterministic      < 10ms execution      │
│                                                                         │
│  → 🗣️ Mouth (TTS)   →  👁️ Eyes (Vision)                               │
│    Sarvam → edge-tts     Gemini → OpenRouter                           │
│    → Browser native      ≥ 0.65 confidence gate                        │
│                                                                         │
│  Proof: 108 automated tests passing (75 backend + 33 frontend)         │
└─────────────────────────────────────────────────────────────────────────┘
```

**Key Features:**

| Feature | Description |
|---|---|
| 🎤 **Zero-Keyboard Voice UI** | One pulsing `Bolo / بولیں / Speak` button. Zero text boxes. 4 real multilingual demo clips. |
| 🛡️ **Deterministic Safety Engine** | 100% pure Python rules — double-dose lockout, vital red flags, unknown drug refusal, IST time-slot guards. Zero LLM, zero network, ~0–7ms. |
| 📸 **Pill Camera** | Photograph blister strips → AI identification with ≥0.65 confidence gate. Blurry = refuses to guess. |
| 📄 **Discharge PDF Parser** | Auto-expands `OD/BD/TDS/1-0-1/AC/PC/HS/SOS` → structured care plan with mandatory caregiver confirmation. |
| 👨‍👩‍👦 **Caregiver Dashboard** | Real-time safety trace, IST dose ledger, 108 SOS Bar, 1-Click WhatsApp Brief. |
| 🌐 **Multilingual** | Hindi, Urdu, English, and messy 50/50 Hinglish with mid-sentence self-correction support. |

---

## 🎬 Demo Scenarios

Pre-seeded with **Ramesh Sharma (68)** — Post-Angioplasty + Type-2 Diabetes + Mild COPD:

| # | Scenario | Voice Input | What Happens |
|---|---|---|---|
| ⛔ | **Double-Dose Block** | *"Subah wali BP ki goli le li thi kya? Yeh neeli goli abhi kha lu?"* | Matches Telma-H 40mg (taken 08:10 AM IST) → **blocks repeat dose** → logs caregiver warning |
| 🚨 | **SpO₂ Emergency** | *"Saans phool rahi hai, oxygen meter 89 dikha raha hai"* | Instructs 3 LPM Oxygen + upright posture → fires **108 SOS Bar** → builds WhatsApp brief |
| ⚠️ | **High Sugar** | *"Mera sar chakkar kha raha hai aur sugar 260 aa rahi hai"* | Separates vital 260 mg/dL from symptom → triggers hyperglycemia safety guidance |
| ✅ | **Pill Camera** | Photo of Telma-H vs unlisted Brufen | Vision AI verifies (≥0.65 confidence) → refuses unlisted drug → meal queries never hallucinate drug names |

---

## 🏗️ Tech Stack

### Backend
| Layer | Technology |
|---|---|
| Framework | FastAPI + Uvicorn |
| Database | SQLModel ORM (SQLite ↔ PostgreSQL portable) |
| STT (Ear) | Sarvam `saaras:v3` → Groq `whisper-large-v3-turbo` → Gemini Flash audio |
| Intent NLU (Brain) | Groq `openai/gpt-oss-20b` → Gemini `gemini-3-flash-preview` → OpenRouter `gemma-4-26b` → Local Deterministic Fallback |
| Safety Engine (Heart) | 100% In-House Pure Python — zero external dependencies |
| TTS (Mouth) | Sarvam `bulbul:v2` → Microsoft `edge-tts` → Browser `SpeechSynthesis` |
| Vision (Eyes) | Gemini `gemini-3-flash-preview` → `gemini-3.1-flash-lite` → OpenRouter vision |
| Privacy | Deterministic PII scrubbing (phone, Aadhaar, email) before any AI call |
| Security | XML prompt fencing, magic-byte upload checks, sliding-window rate limiting |

### Frontend
| Layer | Technology |
|---|---|
| Framework | React 18 + TypeScript |
| Styling | Tailwind CSS |
| Icons | Lucide React |
| Audio | MediaRecorder API + Web Audio API (waveform) |
| TTS Fallback | Browser `SpeechSynthesis` API |
| Testing | Vitest + Testing Library |
| Build | Vite (1,601 modules) |
| Hosting | Vercel (PWA / Mobile-First SPA) |

### Infrastructure
| Component | Service |
|---|---|
| Frontend Hosting | Vercel |
| Backend Hosting | Render |
| Caregiver Messaging | Stateless `wa.me/` deep links (zero Meta API fees) |
| Emergency Calling | Native `tel:108` on mobile browsers |

---

## 🛡️ Zero Single Point of Failure

Every layer has **automatic multi-tier failover**:

```
If LLMs get expensive    → Safety engine uses ZERO LLMs (pure Python, $0 cost)
                         → Intent NLU degrades to local deterministic extractor

If STT/TTS stops         → 3-tier automatic failover across independent providers
                         → Ultimate fallback: browser speaks locally on-device

If Vision APIs fail      → Low confidence (< 0.65) refuses to guess
                         → Caregivers manually review/enter care plans

If WhatsApp gets costly  → wa.me deep links = zero per-message fees
                         → SQLModel runs on free SQLite or managed PostgreSQL
```

---

## 🧪 Test Suite

```bash
# Run everything
./scripts/verify_all.sh
```

| Suite | Result |
|---|---|
| Backend `pytest` | **75/75 passing** — dose lockouts, IST/cross-midnight safety, PII scrubbing, STT/TTS fallbacks, vision parsing, 6 E2E judge scenarios |
| Frontend `vitest` | **33/33 passing** — 10 test files |
| TypeScript | Clean `tsc --noEmit` |
| Production Build | Clean Vite build (1,601 modules) |
| **Total** | **108 automated tests passing** ✅ |

---

## 🚀 Quick Start

### One-Command Docker Compose (Recommended)
Starts both backend (`:8000`) and frontend (`:5173`) with **zero secret keys required**:
```bash
docker compose up --build
```
Then open **http://localhost:5173** in your browser.

### Manual Setup
#### Prerequisites
- Python ≥ 3.11
- Node.js ≥ 18

### Backend
```bash
cd backend
pip install -e ".[dev]"

# Set environment variables (see backend/.env.example)
# Required: GROQ_API_KEY, GEMINI_API_KEY, SARVAM_API_KEY, OPENROUTER_API_KEY

uvicorn main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### Run Tests
```bash
# Backend
cd backend && pytest

# Frontend
cd frontend && npm test

# Everything
./scripts/verify_all.sh
```

---

## 📊 Market Opportunity

- **173M+ seniors (60+) in India by 2026** — growing 41% per decade *(UNFPA India Ageing Report 2023)*
- **14M+ senior hospital discharges/year** — 8.1% hospitalization rate among 60+ *(NSSO 80th Round)*
- **44% of seniors have active chronic illness** — cardiovascular + diabetes leading
- **>₹34,000 average hospital stay cost** — every medication-error readmission is a financial shock

---

## 📂 Project Structure

```
discharge-saathi/
├── backend/
│   ├── main.py                 # FastAPI application entry
│   ├── config.py               # Environment & API configuration
│   ├── models.py               # SQLModel database schemas
│   ├── seed.py                 # Demo patient seeder (Ramesh Sharma)
│   ├── intent_service.py       # Multi-tier NLU with deterministic fallback
│   ├── safety_engine.py        # 100% deterministic clinical safety rules
│   ├── stt_service.py          # 3-tier Speech-to-Text pipeline
│   ├── tts_service.py          # 3-tier Text-to-Speech pipeline
│   ├── vision_service.py       # Pill camera & discharge PDF parser
│   ├── response_composer.py    # Multilingual clinical response templates
│   ├── caregiver_service.py    # WhatsApp brief & caregiver alerts
│   ├── lexicon.py              # Vernacular drug alias dictionary
│   ├── privacy.py              # Deterministic PII scrubber
│   ├── security.py             # Prompt injection & upload hardening
│   ├── routes.py               # API route handlers
│   └── tests/                  # 75 pytest tests
├── frontend/
│   └── src/
│       ├── App.tsx                      # Root app with routing
│       ├── SplitScreenJudgeShell.tsx    # Desktop judge view
│       ├── ParentVoiceConsole.tsx       # Zero-keyboard senior UI
│       ├── PillCameraModal.tsx          # Pill strip camera check
│       ├── VoiceEngineTrace.tsx         # Real-time safety trace
│       ├── EmergencySOSBar.tsx          # 108 emergency bar
│       ├── WhatsAppShareCard.tsx        # 1-Click caregiver brief
│       ├── DemoPatientLoader.tsx        # Demo patient controls
│       └── SampleVoiceChips.tsx         # Pre-recorded demo clips
├── scripts/
│   └── verify_all.sh           # Full test suite runner
└── README.md
```

---

## 🗺️ Launch Plan

**Growth is built into the product — the WhatsApp Viral Loop:**

1. **Son sets up Dad** → snaps discharge sheet, saves PWA to home screen in 60 seconds
2. **WhatsApp brief auto-shares** → son sends care summary to sister in another city
3. **Sister sets up mother-in-law** → each family naturally recruits 2–3 more

| Phase | Timeline | Strategy |
|---|---|---|
| **Phase 1** | Weeks 1–4 | First 500 families via caregiver WhatsApp groups + pharmacy QR cards |
| **Phase 2** | Months 2–4 | Hospital discharge desk B2B2C partnerships |
| **Phase 3** | Months 5–12 | Regional languages (Marathi, Tamil, Telugu, Bengali) + Freemium + B2B SaaS |

---

## 🏅 What Makes DischargeSaathi Different?

| Competitor | What They Do | Gap DischargeSaathi Fills |
|---|---|---|
| Sanjeevaani | Pre-visit symptom triage | Stops at the clinic door. No post-discharge dose safety. |
| SehatBol AI | Symptom checker chatbot | No deterministic drug lockouts, no vernacular voice. |
| Pharmi | Pharmacy B2B inventory | No patient-facing voice UI, no safety engine. |
| MedGuard | Drug-drug interaction DB | No real-time dose tracking, no Hinglish/Urdu voice. |

**No existing product does deterministic double-dose lockouts in Indian vernacular with zero-keyboard voice.**

---

## 👥 Team

<table>
  <tr>
    <td align="center"><strong>Mir Mehran</strong><br/>Full-Stack Developer<br/><em>Backend architecture, safety engine, voice pipeline, frontend UI</em></td>
    <td align="center"><strong>Ahtisham Qayoom</strong><br/>Collaborator & Strategist<br/><em>Product strategy, pitch deck, testing & validation</em></td>
  </tr>
</table>

**Built for India Runs on Voice — Scaler × Wispr Flow Hackathon 2026**

---

## 📄 License

This project was built for the [India Runs on Voice (Scaler × Wispr Flow 2026)](https://indiarunsonvoice.com) hackathon.

---

<p align="center">
  <strong>🌐 <a href="https://discharge-saathi.vercel.app">Try DischargeSaathi Now</a></strong><br/>
  <em>No login. No install. Open on any phone browser.</em><br/><br/>
  <strong>Because recovery doesn't stop at discharge.</strong> 🏥
</p>
