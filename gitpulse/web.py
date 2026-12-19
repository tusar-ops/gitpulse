from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .insights import TRACKS, analyze, health, roadmap

app = FastAPI(title="GitPulse")
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


@app.get("/", response_class=HTMLResponse)
def home():
    return Path(__file__).with_name("dashboard.html").read_text(encoding="utf8")


def checked(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/profile/{name}")
def profile(name: str):
    data = checked(analyze, name)
    data["tracks"] = {role: roadmap(data["languages"], role) for role in TRACKS}
    return data


@app.get("/api/health/{owner}/{repo}")
def checklist(owner: str, repo: str):
    return checked(health, owner + "/" + repo)
