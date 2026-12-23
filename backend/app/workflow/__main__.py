"""Re-run a saved alert bundle from a file without the web server."""

import argparse
import asyncio
import json
from pathlib import Path

from . import Bundle, investigate
from .contracts import TOOLS
from .model import GeminiAdapter
from .scenarios import HUBS, SCENARIOS, simulate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--bundle", type=Path)
    origin.add_argument("--simulate", choices=SCENARIOS)
    parser.add_argument("--hub", choices=HUBS, default="MEM")
    parser.add_argument("--hide-quota", action="store_true")
    parser.add_argument(
        "--gemini",
        action="store_true",
        help="Send scoped observations to configured Gemini model",
    )
    args = parser.parse_args()
    if args.bundle:
        try:
            bundle = Bundle.model_validate_json(args.bundle.read_bytes())
            if set(bundle.observations) - set(TOOLS):
                raise ValueError()
        except (OSError, ValueError):
            parser.error(
                "Expected an accessible JSON bundle with supported observation sources."
            )
    else:
        bundle = simulate(args.simulate, args.hub, args.hide_quota)
    model = GeminiAdapter.from_env(timeout_seconds=6) if args.gemini else None
    result = asyncio.run(investigate(bundle.alert, bundle, model=model))
    result["source"] = "Snapshot" if args.bundle else "Simulation"
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
