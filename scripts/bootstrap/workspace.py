"""Launch the isolated Mac CPU and BI workspace. Nothing attaches to an existing stack."""

import argparse
import asyncio
from pathlib import Path

from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import boundary, posture, require
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_viewer import chrome
from scripts.validation.project import disposable, loopback


async def workspace(project, *, interactive, inspect_network=None):
    async with fixture(project) as (api, prior, saved):
        posture(project.compose)
        await boundary("http://127.0.0.1:" + project.env["KESTREL_WEB_PORT"])
        saved.current()
        require((await api.getTurn(turn_id=prior["turn_id"]))["result_id"] == str(saved.fixed), "T4")
        totals(project.compose, 0)
        if inspect_network:
            from scripts.validation.gateway_window import compare, snapshot

            gateway = inspect_network(project)
            before = snapshot(gateway)
        if interactive:
            print("Opening the private comparison in a fresh Chrome session.", flush=True)
            print("Choose Create private dashboard under the fourth answer to try the editor.")
            print("This temporary session ends on sign out, tab close or after ten minutes.", flush=True)
        routes = chrome(project, "desktop" if interactive else "check")
        require({"getThread", "listThreads", "listBranches", "listTurns"} <= routes, "workspace")
        if not interactive:
            if inspect_network:
                require(inspect_network(project) == gateway, "same private gateway through sign out")
                health, inbound = compare(before, snapshot(gateway))
                print(
                    "PASS K35 gateway interval,",
                    health,
                    "local health checks,",
                    inbound,
                    "accepted TCP connections beyond health, no unexplained active opens or datagrams",
                )
            totals(project.compose, 0)
            require(
                sql(project.compose, "control", "SELECT count(*) FROM kestrel.turns") == b"4",
                "original turns only",
            )
            print("PASS clean workspace. Four answered turns, no dashboard writes, signed out.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--open", action="store_true", help="Open a ten-minute synthetic analyst session")
    mode.add_argument(
        "--check", action="store_true", help="Verify readiness and sign out in headless Chrome"
    )
    parser.add_argument("--media", type=Path, help="Use a verified, loaded K35 ARM64 release")
    parser.add_argument("--trusted-sha256", help="Independently retained receipt digest")
    args = parser.parse_args()
    if (args.media is None) != (args.trusted_sha256 is None):
        parser.error("--media and --trusted-sha256 are required together")
    if args.media is not None:
        from scripts.validation.compose_received import deployment, network_snapshot, observed

        with deployment(args.media.absolute(), args.trusted_sha256, "boards") as (trial, roles):
            asyncio.run(
                workspace(
                    trial,
                    interactive=args.open,
                    inspect_network=network_snapshot if args.check else None,
                )
            )
            observed(trial.compose, roles, {"api", "worker", "web", "superset", "bi-adapter"})
        return
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(workspace(trial, interactive=args.open))


if __name__ == "__main__":
    main()
