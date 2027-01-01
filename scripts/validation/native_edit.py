"""Isolated Superset-side owner update, passed on stdin by the K30 QA operator only."""

import json
import logging
import os
import re
import sys
from importlib.metadata import version
from pathlib import Path
from uuid import UUID


def require(ok):
    if not ok:
        raise RuntimeError("Owner update refused")


def edit():
    require(
        os.getuid() == 1000
        and sys.flags.isolated
        and version("apache-superset") == "6.1.0"
        and os.environ.get("KESTREL_BI") == "compose_synthetic"
        and re.fullmatch("kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_DRAFT_PROJECT", ""))
        and not Path("/run/kestrel/bi-approvals/current").exists()
    )
    # An immutable marker from the isolated operator's own checked receipt.
    marker = UUID("OPERATOR_MARKER")
    from flask import g
    from flask_login import login_user
    from superset.app import create_app

    app = create_app()
    with app.test_request_context(base_url="https://127.0.0.1"):
        from superset import db
        from superset import security_manager as sm
        from superset.commands.chart.update import UpdateChartCommand
        from superset.models.slice import Slice

        accounts = json.loads(Path("/run/kestrel/bi-private/identities").read_bytes())
        user = sm.auth_user_db("kestrel_india", accounts[0])
        require(user and user.active and login_user(user))
        g.user = user
        require(sm.has_access("can_write", "Chart"))
        chart = db.session.query(Slice).filter_by(uuid=marker).one()
        require(chart.owners == [user] and chart.created_by_fk == user.id and len(chart.dashboards) == 1)
        draft = chart.dashboards[0]
        require(draft.owners == [user] and not draft.roles and not draft.published)
        require(chart.description == "Kestrel 6.1.0 · Private comparison v1")
        name = "Private synthetic review"
        updated = UpdateChartCommand(chart.id, {"description": name}).run()
        require(updated.description == name and updated.uuid == marker)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    status = os.fdopen(os.dup(1), "w")
    with open(os.devnull, "w") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    try:
        edit()
    except Exception as exc:
        trace = exc.__traceback__
        while trace.tb_next and trace.tb_next.tb_frame.f_code.co_filename == "<stdin>":
            trace = trace.tb_next
        print("refused", type(exc).__name__, trace.tb_lineno, file=status, flush=True)
        raise SystemExit(1) from None
    print("changed", file=status, flush=True)
