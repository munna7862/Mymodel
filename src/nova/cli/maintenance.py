"""Explicit CLI worker. Never start generation for a preview or status request."""
import argparse
import json
import sqlite3
import sys

import httpx
import yaml
from sqlalchemy.exc import SQLAlchemyError

from nova.model.ollama import OllamaProvider
from nova.scheduler.maintenance import Maintenance, Policy, plan, status
from nova.scheduler.resource_manager import ResourceGovernor


async def run_maintenance(args: argparse.Namespace) -> int:
    try:
        if args.action == "status":
            print(status().model_dump_json(indent=2))
            return 0
        policy = Policy.load(args.config)
        if args.action == "plan":
            jobs = await plan(policy)
            print(json.dumps([job.model_dump() for job in jobs], indent=2))
            return 0
        governor = ResourceGovernor.from_yaml(args.config)
        # Do not send local research through environment-configured HTTP proxies.
        async with httpx.AsyncClient(base_url="http://127.0.0.1:11434", trust_env=False,
                                     timeout=policy.timeout_seconds) as client:
            provider = OllamaProvider(model_name=args.model, client=client, max_retries=1)
            scheduler = Maintenance(policy, provider, governor)
            if args.action == "run":
                cycle = await scheduler.cycle()
                print(cycle.model_dump_json())
                return int(cycle.state in {"error", "provider_blocked"})
            async for cycle in scheduler.watch():
                print(cycle.model_dump_json(), flush=True)
        return 0
    except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error, SQLAlchemyError, yaml.YAMLError):
        print("Maintenance unavailable. Check the scheduler configuration and local databases.", file=sys.stderr)
        return 1
