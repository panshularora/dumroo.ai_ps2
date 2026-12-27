"""Shared test setup: a clean network for every test, and no model calls."""

import pytest

from trustmesh import trust
from trustmesh.db import Database
from trustmesh.office import Office


class DirectOffice(Office):
    """The office without the web server in between, so that tests are fast.

    Messages are signed and checked exactly as usual. tests/test_api.py uses the real server.
    """

    def _start_server(self):
        pass

    def _stop_server(self):
        pass

    def post(self, path, message):
        network = self.network
        return network.register(message) if path == "/agents" else network.receive(message)

    def score(self, agent, capability="log.detect"):
        with self.network.db.transaction() as conn:
            return round(trust.score_of(conn, agent.agent_id, capability), 3)

    def rows(self, query, *values):
        with self.network.db.transaction() as conn:
            return [dict(row) for row in conn.execute(query, values)]

    def messages(self, kind):
        return [r["message"] for r in self.rows("SELECT * FROM events WHERE kind = ?", kind)]


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "test.db")


@pytest.fixture
def office(tmp_path):
    """An open office with only the two seeds in it."""
    with DirectOffice(tmp_path) as office:
        yield office


@pytest.fixture
def full_office(office):
    """An open office with all the usual agents."""
    office.bring_in_everybody()
    office.by_name = {agent.profile.display_name: agent for agent in office.agents.values()}
    return office
