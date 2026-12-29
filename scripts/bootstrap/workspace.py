"""Launch the isolated Mac CPU and BI workspace. Nothing attaches to an existing stack."""

import argparse
import asyncio

from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import boundary, posture, require
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_viewer import chrome
from scripts.validation.project import disposable, loopback


async def workspace(project, *, interactive):
    async with fixture(project) as (api, prior, saved):
        posture(project.compose)
        await boundary("http://127.0.0.1:" + project.env["KESTREL_WEB_PORT"])
        saved.current()
        require((await api.getTurn(turn_id=prior["turn_id"]))["result_id"] == str(saved.fixed), "T4")
        totals(project.compose, 0)
        if interactive:
            print("Opening the private comparison in a fresh Chrome session.", flush=True)
            print("Choose Create private dashboard under the fourth answer to try the editor.")
            print("This temporary session ends on sign out, tab close or after ten minutes.", flush=True)
        routes = chrome(project, "desktop" if interactive else "check")
        require({"getThread", "listThreads", "listBranches", "listTurns"} <= routes, "workspace")
        if not interactive:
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
    args = parser.parse_args()
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(workspace(trial, interactive=args.open))


if __name__ == "__main__":
    main()
