# RELAY Frontend

Production-style React/TypeScript dashboard for Relay incident investigations.

## Stack

- React 19 and TypeScript
- Vite
- Tailwind CSS
- Lucide React
- Recharts
- React Flow
- Vitest and Testing Library

## Run in demo mode

```powershell
cd FedEx_IITM-main/frontend
npm install
$env:VITE_DEMO_MODE="true"
npm run dev
```

Open the Vite URL printed in the terminal, normally `http://localhost:5173`.

Demo mode uses clearly labelled synthetic fixtures. It does not claim live infrastructure monitoring or Gemini verification.

## Backend mode

```powershell
$env:VITE_DEMO_MODE="false"
$env:VITE_BACKEND_URL="http://127.0.0.1:8000"
npm run dev
```

The centralized API service is in `src/services/api.ts`.

## Build and test

```powershell
npm run build
npm test
```

## Dashboard pages

- Overview: metrics, charts, filtering and incident table
- Investigation: summary, workflow, RCA, evidence, graph, proof gates, verification and counterfactual testing
- Investigation trace: chronological evidence and decision audit
- Human review: accepted/rejected/further-investigation review workflow

## Expected backend contracts

- `GET /incidents`
- `GET /incidents/:incidentId`
- `POST /investigations/:incidentId/start`
- `GET /investigations/:incidentId/report`
- `GET /investigations/:incidentId/trace`
- `POST /incidents/:incidentId/review`

The frontend uses `InvestigationReport` in `src/types.ts`. Backend payloads should preserve Person 3's sample fields.
