"""The office: one computer that runs the network's web server and our own agents.

The office is not part of the network. It holds the agents' private keys, which the network
never sees, carries their messages over HTTP and gives each hired agent its turn.
"""

import secrets
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from nacl.signing import SigningKey

from trustmesh import config, control, identity, jobs, llm, logs
from trustmesh.agents.base import Agent, Profile
from trustmesh.agents.detector import Detector
from trustmesh.agents.lead import Lead
from trustmesh.agents.reporter import Reporter
from trustmesh.agents.trial_desk import TrialDesk
from trustmesh.api import create_app
from trustmesh.db import Database
from trustmesh.models import Refused
from trustmesh.network import Network

GOAL = "Find out who attacked our server last night, and write it up."

DETECT, WRITE = ["log.detect"], ["report.write"]
TRIAL_DESK = Profile("Trial Desk", "trustmesh", "Tests newcomers", ["trial.run"], ["hire:agents"])
LEAD = Profile("Lead", "northwind", "Runs investigations", ["incident.lead"], ["hire:agents"])
DETECTOR = Profile("Detector", "pixel-labs", "Finds attackers in logs", DETECT, ["read:logs"])
REPORTER = Profile("Reporter", "quill-works", "Writes reports", WRITE, ["write:report"])
DETECTOR_B = Profile("Detector-B", "bluebird", "Counts failed logins", DETECT, ["read:logs"])
REPORTER_B = Profile("Reporter-B", "papermill", "Fills in a template", WRITE, ["write:report"])
ARCHIVIST = Profile("Archivist", "old-records", "Never asked to read our logs", DETECT, [])


class Office:
    """The server, the agents and their keys. Use it in a `with` block."""

    def __init__(self, folder: Path, live: bool = False, port: int = 0) -> None:
        self.folder = folder
        self.live = live  # ask a real model, or use the rules
        self.pace = 0.0  # seconds to wait before each message, so that people can follow a job
        self.port = port  # 0 means any free port
        self.admin_token = config.ADMIN_TOKEN or secrets.token_urlsafe(12)
        self.agents: dict[str, Agent] = {}
        self.job_thread: threading.Thread | None = None
        network_key = self._key("network")
        # Whoever wants to check the receipts needs only this half of the key.
        (folder / "network.pub").write_text(identity.public_key_of(network_key), encoding="utf-8")
        seeds = [self._key(profile.display_name) for profile in (TRIAL_DESK, LEAD)]
        self.network = Network(
            Database(folder / "trustmesh.db"), network_key, map(identity.public_key_of, seeds)
        )

    def __enter__(self) -> "Office":
        """Open the office: start the server, clean up after a crash, bring in the two seeds."""
        self._start_server()  # first: without a free port, another server is still at work here
        self._close_everything("the server was restarted")
        self.trial_desk = self.join(TrialDesk, TRIAL_DESK)
        self.lead = self.join(Lead, LEAD)
        return self

    def __exit__(self, *_error: object) -> None:
        """Close the office. A job that is still running ends here, and the log says why."""
        self._close_everything("the server was stopped")
        if self.job_thread:
            self.job_thread.join(timeout=5)  # its next message is refused, and that ends it
        self._stop_server()

    # --- Agents -----------------------------------------------------------------------------

    def join(self, kind: type[Agent], profile: Profile, with_trials: bool = False) -> Agent:
        """Give an agent a desk here and let it join the network."""
        agent = kind(profile, self._key(profile.display_name), self)
        if agent.agent_id in self.agents:  # the key file has the name of the agent
            raise ValueError(f"{profile.display_name} already has a desk in this office")
        self.agents[agent.agent_id] = agent
        try:
            agent.register()
        except Refused as refusal:
            if refusal.code != "already_registered":
                raise
            return agent  # the network remembers it from before a restart
        if with_trials:
            for capability in profile.capabilities:
                self.trial_desk.test(agent.agent_id, capability)
        return agent

    def bring_in_everybody(self) -> None:
        """Fill the network with the usual agents. Only two of them have earned trust so far.

        The newcomers are plain scripts, also in live mode. The network does not care how an
        agent works, and the one that takes over must not repeat the mistake of the same model.
        """
        self.join(Detector, DETECTOR, with_trials=True)
        self.join(Reporter, REPORTER, with_trials=True)
        self.join(Detector, DETECTOR_B).is_script = True
        self.join(Reporter, REPORTER_B).is_script = True
        self.join(Detector, ARCHIVIST)

    def deliver(self, worker_id: str, contract_id: str) -> None:
        """Give a hired agent its turn, and wait until it is done or its time is up.

        It works in a thread of its own, so an agent that crashes or hangs does not take the job
        down with it: the network closes the contract, and the requester hires somebody else.
        """
        if worker_id not in self.agents:
            return  # it joined from another computer, so it has no desk here
        no_model: list[llm.ModelError] = []

        def turn() -> None:
            try:
                self.agents[worker_id].take(contract_id)
            except Refused:
                pass  # a person stopped it, for example. The reason is in the log
            except llm.ModelError as error:
                no_model.append(error)

        thread = threading.Thread(target=turn, daemon=True)
        thread.start()
        thread.join(config.ATTEMPT_SECONDS * 1.25)  # by then the network has closed the contract
        if no_model:
            raise no_model[0]  # live mode never goes on without its model

    def hold_trials(self, job_id: str, capability: str) -> bool:
        """Ask the Trial Desk to test a newcomer for a job. Say whether anybody passed."""
        return self.trial_desk.hold_trials(job_id, capability)

    def post(self, path: str, message: dict) -> dict:
        """Carry one message to the network over HTTP. A refusal is raised as Refused."""
        time.sleep(self.pace)
        reply = self.http.post(path, json=message)
        answer = reply.json()
        if reply.is_error:
            raise Refused(answer["code"], answer["detail"])
        return answer

    def look(self, path: str, **query: object) -> dict | list:
        """Read something from the network as its owner, a person with the admin token."""
        reply = self.http.get(path, params=query, headers={"X-Admin-Token": self.admin_token})
        reply.raise_for_status()
        return reply.json()

    def press(self, path: str) -> None:
        """Press one of the owner's buttons, for example /admin/stop-all."""
        reply = self.http.post(path, headers={"X-Admin-Token": self.admin_token})
        reply.raise_for_status()

    # --- Jobs -------------------------------------------------------------------------------

    def start_job(self, seed: int) -> str:
        """Create a job and let the Lead work on it in the background."""
        lines, _ = logs.generate(seed)
        with self.network.db.transaction() as conn:
            job_id = jobs.create(conn, self.lead.agent_id, GOAL, lines)
        llm.start_counting()
        work = (job_id, lines, seed)
        self.job_thread = threading.Thread(target=self._work, args=work, daemon=True)
        self.job_thread.start()
        return job_id

    def run_job(self, seed: int) -> str:
        """Do a job and wait until it has ended."""
        job_id = self.start_job(seed)
        self.job_thread.join()
        return job_id

    def _work(self, job_id: str, lines: list[str], seed: int) -> None:
        """Let the Lead do a job, and make sure that the job is closed whatever happens."""
        problem = "the Lead ended without finishing the job"
        try:
            self.lead.run(job_id, GOAL, lines, seed)
        except (Refused, llm.ModelError) as error:  # a person stopped it, or there is no model
            problem = str(error)
        finally:
            with self.network.db.transaction() as conn:
                control.fail_job(conn, job_id, problem)  # nothing to do if it has ended

    def _close_everything(self, reason: str) -> None:
        with self.network.db.transaction() as conn:
            control.close_everything(conn, reason)

    # --- The server and the keys ------------------------------------------------------------

    def _start_server(self) -> None:
        """Run the real web server in the background. Everything goes over real HTTP."""
        app = create_app(self.network, self)
        settings = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning")
        self.server = uvicorn.Server(settings)
        self.server_thread = threading.Thread(target=self.server.run, daemon=True)
        self.server_thread.start()
        while not self.server.started:
            if not self.server_thread.is_alive():
                raise SystemExit(f"The server could not start. Is port {self.port} in use?")
            time.sleep(0.01)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.http = httpx.Client(base_url=self.url, trust_env=False, timeout=30)

    def _stop_server(self) -> None:
        self.http.close()
        self.server.should_exit = True
        self.server_thread.join()

    def _key(self, name: str) -> SigningKey:
        """Read a private key. Each key has its own file and never leaves this computer."""
        return identity.load_or_create_key(self.folder / "keys" / f"{name}.key")
