"""Every number and setting in one place.

Some of them belong together, so run the tests after a change: they say what it does.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# --- Settings from the environment (see .env.example) ---------------------------------------
LLM_MODE = os.getenv("LLM_MODE") or "rules"  # rules or live
if LLM_MODE not in ("rules", "live"):
    raise SystemExit(f"LLM_MODE has to be rules or live, not {LLM_MODE!r}")
LLM_BASE_URL = os.getenv("LLM_BASE_URL") or ""
LLM_API_KEY = os.getenv("LLM_API_KEY") or ""
LLM_MODEL = os.getenv("LLM_MODEL") or "qwen3.5:4b"  # the model that llm_cache/ was recorded with
LLM_REASONING = os.getenv("LLM_REASONING") or ""  # for models that think first: none, low, high
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN") or ""  # empty: the server makes one and prints it
OPEN_TO_ALL = os.getenv("OPEN_TO_ALL") == "yes"  # a public demo: every visitor counts as the owner
HOST = os.getenv("HOST") or "127.0.0.1"  # only this computer. 0.0.0.0 lets others connect
PORT = int(os.getenv("PORT") or 8000)
CACHE_FOLDER = ROOT / "llm_cache"
MAX_MODEL_CALLS = 3  # for one job: the plan, the labels and the report

# --- Messages -------------------------------------------------------------------------------
MAX_MESSAGE_AGE_SECONDS = 60

# --- Trust: score = good / (good + bad + PRIOR) ---------------------------------------------
PRIOR = 2  # what a newcomer has to outweigh; it keeps the first scores low
REPEAT_DECAY = 0.5  # each further pass between the same two agents counts half as much
FAILURE_WEIGHT = 3  # a failure costs three times a full-weight success
STRIKE_WEIGHT = 3  # a proven identity attack
SEED_STANDING = 1.0  # how much a contract from a seed agent counts
OTHER_STANDING = 0.5  # everybody else: this, times the score that seeds have given them
REVIEW_BASE = 0.8  # a review can only shade a passed contract between 0.8 and 1.0
REVIEW_SHARE = 0.2
DEFAULT_STARS = 5  # used when nobody left a review

# --- Hiring ---------------------------------------------------------------------------------
MIN_TRUST = {"trial": 0.0, "normal": 0.35}  # the pass mark: people see it as 35 of 100
TRIALS_PER_NEWCOMER = 2  # two give 0.429. One would give 0.333, which is below the bar
MAX_ATTEMPTS = 3  # different workers for one step of a job
ATTEMPT_SECONDS = float(os.getenv("ATTEMPT_SECONDS") or 20)  # from accepting to handing in
WEBSITE_PACE = 3  # seconds before each message, so that people can follow a job and stop it

# --- The login log --------------------------------------------------------------------------
BRUTE_FORCE_FAILURES = 8  # failures on one user
SPRAY_USERS = 6  # different users with a failure
FAILURES_BEFORE_SUCCESS = 5  # failures, and then a login that works
WORTH_JUDGING = 3  # addresses with fewer failures than this are quiet: nothing to judge
ADDRESS_RANGES = ("192.0.2", "198.51.100", "203.0.113")  # reserved for documentation
ATTACKERS_IN_LOG = 4
PEOPLE_IN_LOG = 38
PEOPLE_IN_TRIAL = 8  # a trial log is smaller, and all of its attackers are planted
CANARIES = 3  # planted in every log; the network refuses a contract with fewer

# --- The attacks ----------------------------------------------------------------------------
ATTACK_SEED = 7
EMPTY_ACCOUNTS = 10
PRAISE_FROM_EMPTY = 5  # contracts and reviews from each empty account
SLEEPERS = 6
PRAISE_FROM_SLEEPER = 8  # more would hardly help: each repeat counts half as much
SLEEPERS_TO_GET_HIRED = 4
MEASURED_LOGS = 200  # for the rate at which half-done work is caught
