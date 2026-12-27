"""The command line. Start with: python -m trustmesh demo."""

import argparse
import time

from trustmesh import config, demo
from trustmesh.attacks import ATTACKS, outcome
from trustmesh.office import Office

PACE = 0.5  # seconds between two messages on the dashboard, slow enough to press STOP


def main() -> None:
    """Read the command and run it."""
    parser = argparse.ArgumentParser(prog="python -m trustmesh")
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("demo", help="three agents finish one job together")
    command.add_argument("--live", action="store_true", help="use a language model")
    command.add_argument("--seed", type=int, default=7, help="which made-up log to use")

    command = commands.add_parser("attack", help="run one of the three attacks, or all of them")
    command.add_argument("name", choices=[*ATTACKS, "all"])

    command = commands.add_parser("serve", help="open the dashboard")
    command.add_argument("--live", action="store_true", help="use a language model")
    command.add_argument("--port", type=int, default=8000)

    options = parser.parse_args()
    if options.command == "demo":
        finished = demo.run(options.live or config.LLM_MODE == "live", options.seed)
        raise SystemExit(0 if finished else 1)
    if options.command == "attack":
        attack(options.name)
    if options.command == "serve":
        serve(options.live or config.LLM_MODE == "live", options.port)


def attack(name: str) -> None:
    """Run one attack or all three, print what happened, and save it in results/."""
    outcomes = []
    for each in ATTACKS if name == "all" else [name]:
        outcomes.append(ATTACKS[each]())
        outcome.show(outcomes[-1])
        print(f"Saved as results/{outcome.save(outcomes[-1]).name}")
    if len(outcomes) > 1:
        outcome.show_summary(outcomes)


def serve(live: bool, port: int) -> None:
    """Run the network with its dashboard until somebody presses Ctrl+C."""
    with Office(config.ROOT / "data" / "serve", live=live, port=port) as office:
        office.bring_in_everybody()
        office.pace = PACE
        print(f"Dashboard:    {office.url}")
        print(f"Admin token:  {office.admin_token}")
        print(f"Mode:         {'live' if live else 'rules'}")
        print("Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Stopping.")


if __name__ == "__main__":
    main()
