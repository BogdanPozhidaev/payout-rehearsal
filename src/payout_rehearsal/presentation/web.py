"""Local readback of stored run results and entry point for the synthetic demo."""

from contextlib import asynccontextmanager
from pathlib import Path
import secrets
from threading import Timer

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..adapters.engine import EngineError
from ..application import Engine, RunStore, read_input, run_dataset
from .report import as_csv, as_json, label, money, timeline


HERE = Path(__file__).resolve().parent


def create_app(engine: Engine, store: RunStore, demo: Path) -> FastAPI:
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.filters.update(label=label, money=money)
    token = secrets.token_urlsafe(32)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "open_browser", None):
            thread = Timer(0.35, app.state.open_browser, args=(app.state.browser_url,))
            thread.daemon = True
            thread.start()
        yield

    app = FastAPI(title="Payout Rehearsal", docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def local_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'none'; "
            "frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )
        return response

    def get_run(run_id: str):
        run = store.get(run_id)
        if run is None:
            raise HTTPException(404, "Run not found")
        return run

    @app.get("/")
    def index(request: Request):
        return templates.TemplateResponse(request, "index.html", resources())

    def resources(error=None):
        return {"runs": store.recent(), "token": token, "error": error}

    @app.post("/runs")
    def start(request: Request, csrf: str = Form()):
        if not secrets.compare_digest(csrf.encode("utf-8"), token.encode("ascii")):
            raise HTTPException(403, "Invalid local form token")
        try:
            run = run_dataset(engine, store, read_input(demo))
        except (EngineError, OSError, ValueError) as error:
            return templates.TemplateResponse(request, "index.html", resources(str(error)), status_code=503)
        return RedirectResponse(f"/runs/{run.id}", status_code=303)

    @app.get("/runs/{run_id}")
    def details(request: Request, run_id: str):
        run = get_run(run_id)
        return templates.TemplateResponse(request, "run.html", {"run": run, "rows": timeline(run)})

    @app.get("/runs/{run_id}/findings/{number}")
    def finding(request: Request, run_id: str, number: int):
        run = get_run(run_id)
        findings = run.report.result.get("findings", [])
        if number < 1 or number > len(findings):
            raise HTTPException(404, "Finding not found")
        item = findings[number - 1]
        ids = set(item.get("evidenceIds", []))
        evidence = sorted((entry for entry in run.report.evidence if entry.event_id in ids),
                          key=lambda entry: (entry.observed_at, entry.source, entry.record))
        results = run.report.result
        postings = [
            (side, posting) for side in ("baseline", "candidate")
            for posting in results[side].get("postings", [])
            if ids.intersection(posting["evidenceIds"])
        ]
        return templates.TemplateResponse(request, "finding.html",
                                          {"run": run, "finding": item, "evidence": evidence, "postings": postings})

    @app.get("/runs/{run_id}/report.json", response_class=PlainTextResponse)
    def json_download(run_id: str):
        return Response(as_json(get_run(run_id)), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{run_id}.json"'})

    @app.get("/runs/{run_id}/findings.csv", response_class=PlainTextResponse)
    def csv_download(run_id: str):
        return Response(as_csv(get_run(run_id)), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{run_id}.csv"'})

    return app
