# Twiggy Genie · Phase 1

FastAPI serves the built React page at `/`, the bundled JavaScript and CSS under `/assets/`, and a JSON health check at `/api/health`. The React page calls `/api/health` using a relative URL, so the page and API use the same origin. Vite and Tailwind run during the build. Uvicorn runs the deployed service.

## Run locally

Use Python 3.12 and Node.js 24. Run from the project directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 3000
```

From a second terminal:

```sh
curl --fail --silent --show-error http://127.0.0.1:3000/api/health
curl --fail --silent --show-error http://127.0.0.1:3000/ | rg 'Twiggy Genie'
curl --silent --output /dev/null --write-out '%{http_code}\n' http://127.0.0.1:3000/api/missing
```

Expect `{"status":"ok"}`, the page title, and `404`, respectively. In a browser, the rendered page should show **Hello, world!** and **API connected**.

## Run the deployment image

```sh
docker build -t twiggy-genie:phase1 .
docker run --rm -p 3000:3000 twiggy-genie:phase1
```

A container host can build from the root `Dockerfile`. Point its health check at `/api/health`. The process listens on `PORT`, with `3000` as the image default. The build only copies the source and dependencies needed in each stage. The runtime image contains the Python API and the built frontend.

`.env.example` shows the port setting. Phase 1 uses no credentials. The local server command sets the port directly, while a host can supply `PORT` to the container through its environment settings.

## Deployment status

The Cloud preview serves the app on port 3000 and restarts when the workspace wakes. It requires the workspace owner's sign-in. The local HTTP checks passed for HTML, JavaScript, CSS, health JSON, and a missing API route. The deployment image passed a smoke check with `PORT=3100`. Its Cloud build used a temporary Dockerfile with the workspace CA supplied as a BuildKit secret.

The public Render deployment needs an authenticated Render session and an accessible GitHub repository. The intended service is a Docker Web Service on branch `main`, with the root `Dockerfile` and health check path `/api/health`. After each deployment, verify that both `/` and `/api/health` respond without authentication.

## Files to read

| Path | Purpose |
| --- | --- |
| `backend/app/main.py` | Health check, HTML entry point, and static asset mount |
| `frontend/src/main.jsx` | Renders the hello-world page and checks the API, with loading and retry states |
| `frontend/src/style.css` | Imports Tailwind and sets the pastel background |
| `frontend/index.html` | Browser entry point for the React build |
| `frontend/vite.config.js` | Enables React and Tailwind in Vite |
| `frontend/package.json` and `frontend/package-lock.json` | Frontend build command and locked packages |
| `requirements.txt` | Python direct dependencies |
| `Dockerfile` and `.dockerignore` | Single-service build and its input files |
| `.gitignore` and `.env.example` | Local ignores and environment template |

## Interview practice

1. Why does the React page use `/api/health` instead of a full URL?
2. What does each stage of the Dockerfile produce?
3. What does a successful health check prove at this phase?
