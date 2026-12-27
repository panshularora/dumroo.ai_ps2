"""The front door of the network. Everything an agent does comes in through here.

An agent is known by its key, never by its name. Every message is checked in the same order.
Every refusal has a reason code and is logged. The exceptions are a failed registration and a
message of the wrong shape: they name no agent that the network knows.
"""

import json
import sqlite3
from collections.abc import Collection, Iterator
from contextlib import contextmanager

from nacl.signing import SigningKey

from trustmesh import (
    checks,
    clock,
    config,
    contracts,
    control,
    discovery,
    identity,
    jobs,
    receipts,
    trust,
)
from trustmesh.db import Database, insert, log_event
from trustmesh.models import Envelope, Refused, Registration, read

# What an agent can ask for, the permission it needs, and the function that does it.
# Accepting and submitting need the permission of that kind of work, which contracts.py checks.
ACTIONS = {
    "discover": ("hire:agents", discovery.discover),
    "contract.offer": ("hire:agents", contracts.offer),
    "contract.accept": (None, contracts.accept),
    "contract.submit": (None, contracts.submit),
    "contract.read": (None, contracts.look_at),
    "contract.review": (None, contracts.review),
    "job.plan": (None, jobs.plan),
    "job.finish": (None, jobs.finish),
}


class Network:
    """The rules that hold for every agent, around one database."""

    def __init__(self, db: Database, key: SigningKey, seed_keys: Collection[str]) -> None:
        self.db = db
        self.key = key  # signs the receipts, and is never stored in the database
        self.seed_keys = frozenset(seed_keys)  # from the server's own config, never a request

    def register(self, message: dict) -> dict:
        """Add an agent. Signing the request proves that it really holds the private key."""
        form = read(Registration, message)
        if not identity.is_signed_by(form.public_key, _signed_part(message), form.signature):
            raise Refused("bad_signature", "the request is not signed by the key it registers")
        if not _is_fresh(form.ts):
            raise Refused("stale", "the request is too old, or its clock is wrong")
        agent_id = identity.agent_id_for(form.public_key)
        with self.db.transaction() as conn:
            same_name = _agents_called(conn, form.display_name)
            try:
                insert(
                    conn,
                    "agents",
                    agent_id=agent_id,
                    public_key=form.public_key,
                    display_name=form.display_name,
                    owner=form.owner,
                    description=form.description,
                    capabilities=json.dumps(form.capabilities),
                    permissions=json.dumps(_granted(form)),
                    status="active",
                    is_seed=form.public_key in self.seed_keys,
                    created_at=clock.now(),
                )
            except sqlite3.IntegrityError as error:
                raise Refused("already_registered", "this key is already registered") from error
            sentence = f"{form.display_name} joined, owned by {form.owner}."
            if same_name:
                sentence += " Another agent already uses this name, so it is flagged."
            log_event(conn, "joined", sentence, agent_id=agent_id)
        return {"agent_id": agent_id, "permissions": _granted(form)}

    def receive(self, message: dict) -> dict:
        """Check a signed message, then do what it asks."""
        envelope = read(Envelope, message)
        try:
            with self._transaction() as conn:  # on its own: the nonce stays used, whatever follows
                self._prove_sender(conn, envelope, message)
                contracts.close_late(conn)
            with self._transaction() as conn:
                return self._act(conn, envelope)
        except Refused as refusal:
            with self._transaction() as conn:
                _log_refusal(conn, envelope, refusal)
                if refusal.code == "bad_signature":
                    _strike_impostor(conn, envelope, message)
            raise

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Open a transaction in which every new piece of evidence also gets a receipt."""
        with self.db.transaction() as conn, receipts.for_new_rows(conn, self.key):
            yield conn

    def _prove_sender(self, conn: sqlite3.Connection, envelope: Envelope, message: dict) -> None:
        """Make sure that this agent wrote exactly this message, just now, and only once."""
        agent = _find_agent(conn, envelope.agent_id)
        if agent is None:
            raise Refused("unknown_agent", "nobody with this ID is registered")
        if not identity.is_signed_by(
            agent["public_key"], _signed_part(message), envelope.signature
        ):
            raise Refused("bad_signature", "the signature does not fit the key of this agent")
        if not _is_fresh(envelope.ts):
            raise Refused("stale", "the message is too old, or its clock is wrong")
        try:
            insert(
                conn,
                "nonces",
                agent_id=envelope.agent_id,
                nonce=envelope.nonce,
                seen_at=clock.now(),
            )
        except sqlite3.IntegrityError as error:
            raise Refused("replayed", "this exact message was already used") from error

    def _act(self, conn: sqlite3.Connection, envelope: Envelope) -> dict:
        """Check what the sender may do, and do it. The status is read again on every message."""
        agent = _find_agent(conn, envelope.agent_id)
        if control.everything_is_stopped(conn):
            raise Refused("agent_stopped", "a person has stopped all agents")
        if agent["status"] != "active":
            raise Refused("agent_stopped", f"{agent['display_name']} is {agent['status']}")
        if envelope.action not in ACTIONS:
            raise Refused("bad_request", "the network does not know this action")
        permission, handler = ACTIONS[envelope.action]
        if permission and permission not in json.loads(agent["permissions"]):
            raise Refused("not_permitted", f"this needs the permission {permission}")
        return handler(conn, agent, envelope.body)


def _signed_part(message: dict) -> dict:
    return {key: value for key, value in message.items() if key != "signature"}


def _is_fresh(ts: str) -> bool:
    try:
        return abs(clock.seconds_since(ts)) <= config.MAX_MESSAGE_AGE_SECONDS
    except ValueError:  # not a time at all
        return False


def _granted(form: Registration) -> list[str]:
    """Grant a permission only if it was asked for and the offered work needs it.

    Anybody may ask to hire others. What a contract from a stranger is worth is decided by
    trust, not here.
    """
    needed = {checks.WORK[name].permission for name in form.capabilities if name in checks.WORK}
    return sorted(set(form.permissions) & (needed | {"hire:agents"}))


def _find_agent(conn: sqlite3.Connection, agent_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()


def _agents_called(conn: sqlite3.Connection, name: str) -> int:
    """Count the agents with this name, ignoring capitals."""
    query = "SELECT COUNT(*) FROM agents WHERE LOWER(display_name) = LOWER(?)"
    return conn.execute(query, (name,)).fetchone()[0]


def _log_refusal(conn: sqlite3.Connection, envelope: Envelope, refusal: Refused) -> None:
    agent = _find_agent(conn, envelope.agent_id)
    name = agent["display_name"] if agent else "an unknown agent"
    log_event(
        conn,
        "refused",
        f"Refused {envelope.action} in the name of {name}: {refusal.code} ({refusal.detail}).",
        agent_id=envelope.agent_id,
        details={"code": refusal.code, "action": envelope.action},
    )


def _strike_impostor(conn: sqlite3.Connection, envelope: Envelope, message: dict) -> None:
    """Punish the agent that really signed, if we can prove who that was.

    Never the agent whose name was used: otherwise anybody could ruin an agent by sending bad
    messages in its name. The message must be fresh and the signer still active, so that an old
    forgery cannot be sent again to strike its author twice.
    """
    if not _is_fresh(envelope.ts):
        return
    others = "SELECT * FROM agents WHERE status = 'active' AND agent_id != ?"
    for agent in conn.execute(others, (envelope.agent_id,)).fetchall():
        if identity.is_signed_by(agent["public_key"], _signed_part(message), envelope.signature):
            trust.record_strike(conn, agent["agent_id"], "signed a message as another agent")
            control.change_agent(conn, agent["agent_id"], "quarantine", who="The network")
            return
