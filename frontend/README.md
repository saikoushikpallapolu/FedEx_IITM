# Relay frontend

Follow the [root instructions](../README.md) for the integrated app and [API contracts](../docs/WORKFLOW.md). The entry point renders Workspace.tsx. Vite proxies /api to the loopback FastAPI server on port 8080 during development. The old App.tsx, its service and fixed fixtures remain for reference and their original tests only.

Run npm ci --ignore-scripts, npm test, npm run lint and npm run build using Node 24. The production build is served by FastAPI.
