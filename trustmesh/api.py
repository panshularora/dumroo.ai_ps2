"""The web API. Each route does one thing: check who is asking, then call the network."""

import mimetypes
import secrets
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from trustmesh import config, control, identity, receipts, views
from trustmesh.models import Refused
from trustmesh.network import Network

if TYPE_CHECKING:
    from trustmesh.office import Office

STATIC = Path(__file__).parent / "static"
mimetypes.add_type("text/javascript", ".js")  # some Windows computers say text/plain


class JobRequest(BaseModel):
    """What a person sends to start a job.

    Without a number the log is a new one each time. An agent that knew the number, and had our
    generator, could make the same log again and see which attackers were planted.
    """

    seed: int = Field(default_factory=lambda: secrets.randbelow(10**18))


class FreshFiles(StaticFiles):
    """Let the browser ask each time, so that a changed file shows after a simple reload."""

    def file_response(self, *args: object, **kwargs: object) -> Response:
        """Send the file, and say that the browser may not reuse an old copy unasked."""
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(network: Network, office: "Office") -> FastAPI:
    """Build the web application around one network."""
    app = FastAPI(title="TrustMesh", redoc_url=None)  # /docs already lists every route

    def is_owner(x_admin_token: Annotated[str, Header()] = "") -> bool:
        """Compare in constant time, so that the time taken says nothing about the token."""
        is_right = secrets.compare_digest(x_admin_token.encode(), office.admin_token.encode())
        return is_right or config.OPEN_TO_ALL

    def owner_only(allowed: Annotated[bool, Depends(is_owner)]) -> None:
        if not allowed:
            raise HTTPException(401, "this needs the admin token")

    @app.exception_handler(Refused)
    def refused(_request: Request, refusal: Refused) -> JSONResponse:
        return JSONResponse({"code": refusal.code, "detail": refusal.detail}, status_code=403)

    # --- For agents: every message is signed ------------------------------------------------

    @app.post("/agents")
    def register(message: dict) -> dict:
        return network.register(message)

    @app.post("/messages")
    def receive(message: dict) -> dict:
        return network.receive(message)

    # --- For everybody: nothing secret in here ----------------------------------------------

    app.mount("/static", FreshFiles(directory=STATIC))

    @app.get("/")
    def front_page() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/network")
    def network_page() -> FileResponse:
        return FileResponse(STATIC / "network.html")

    @app.get("/status")
    def status(for_owner: Annotated[bool, Depends(is_owner)]) -> dict:
        with network.db.transaction() as conn:
            return {
                "mode": "live" if office.live else "rules",
                "is_owner": for_owner,  # tells the page whether its token is right
                "open_to_all": config.OPEN_TO_ALL,
                "rules": {
                    "bar": config.MIN_TRUST["normal"],
                    "prior": config.PRIOR,
                    "repeat": config.REPEAT_DECAY,
                    "failure": config.FAILURE_WEIGHT,
                    "tests": config.TRIALS_PER_NEWCOMER,
                    "seconds": config.ATTEMPT_SECONDS,
                },
                "all_stopped": control.everything_is_stopped(conn),
                "job": views.latest_job(conn),
            }

    @app.get("/agents")
    def list_agents() -> list[dict]:
        with network.db.transaction() as conn:
            return views.agents(conn)

    @app.get("/agents/{agent_id}/trust")
    def why_this_score(agent_id: str) -> dict:
        with network.db.transaction() as conn:
            return views.why_this_score(conn, agent_id)

    @app.get("/events")
    def list_events(
        for_owner: Annotated[bool, Depends(is_owner)],
        after: Annotated[int, Query(ge=0, lt=2**63)] = 0,  # as far as SQLite can count
    ) -> list[dict]:
        with network.db.transaction() as conn:
            return views.events(conn, after, for_owner)

    @app.get("/receipts")
    def check_receipts() -> dict:
        with network.db.transaction() as conn:
            return receipts.check_all(conn, identity.public_key_of(network.key))

    # --- For the owner: these need the admin token ------------------------------------------

    @app.post("/jobs", dependencies=[Depends(owner_only)])
    def start_job(request: JobRequest) -> dict:
        return {"job_id": office.start_job(request.seed)}

    @app.get("/jobs/{job_id}", dependencies=[Depends(owner_only)])
    def show_job(job_id: str) -> dict:
        with network.db.transaction() as conn:
            return views.job(conn, job_id)

    @app.post("/attacks/{name}", dependencies=[Depends(owner_only)])
    def run_attack(name: str) -> dict:
        """Run an attack on a separate, clean network. This one is not touched."""
        from trustmesh.attacks import ATTACKS  # here, because the attacks need this file too

        if name not in ATTACKS:
            raise Refused("not_found", "there is no such attack")
        return ATTACKS[name]().as_dict()

    @app.post("/admin/agents/{agent_id}/{action}", dependencies=[Depends(owner_only)])
    def change_agent(agent_id: str, action: Literal["pause", "resume", "quarantine"]) -> dict:
        with network.db.transaction() as conn:
            control.change_agent(conn, agent_id, action)
        return {"done": action}

    @app.post("/admin/jobs/{job_id}/stop", dependencies=[Depends(owner_only)])
    def stop_job(job_id: str) -> dict:
        with network.db.transaction() as conn:
            control.stop_job(conn, job_id)
        return {"done": "stop"}

    @app.post("/admin/stop-all", dependencies=[Depends(owner_only)])
    def stop_all() -> dict:
        with network.db.transaction() as conn:
            control.stop_all(conn)
        return {"done": "stop-all"}

    @app.post("/admin/resume-all", dependencies=[Depends(owner_only)])
    def resume_all() -> dict:
        with network.db.transaction() as conn:
            control.resume_all(conn)
        return {"done": "resume-all"}

    return app
