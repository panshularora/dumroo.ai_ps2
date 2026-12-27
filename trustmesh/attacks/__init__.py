"""The three attacks. Each one runs against the real network, on a clean database."""

from trustmesh.attacks import bad_work, fake_reviews, impersonation

ATTACKS = {
    "impersonation": impersonation.run,
    "fake-reviews": fake_reviews.run,
    "bad-work": bad_work.run,
}
