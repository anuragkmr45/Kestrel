"""K29 control references, receiver authority and independent proof."""

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from time import time
from unittest.mock import Mock, patch
from uuid import uuid4

from pydantic import ValidationError

from apps import board_bi
from apps.board_bi import active, match_chart, match_dashboard, permit, witness
from apps.board_service import read_request
from checks.install import CONTROL, MIGRATIONS, ROOT
from src.kestrel.adapters.board_socket import Call, mode
from src.kestrel.adapters.layout import Completed, positions, request
from src.kestrel.adapters.superset import Tile
from src.kestrel.domain.dashboard import STEPS, TITLE, Binding, Conflict, Intent, Pending, Receipt, Spec
from src.kestrel.worker import review


class BoardServiceTests(unittest.TestCase):
    def setUp(self):
        self.link = Binding(instance=uuid4(), dataset=3, owner=1, source="a" * 64)
        self.fixed = uuid4()
        self.ranked = uuid4()
        spec = Spec(
            dashboard=uuid4(),
            revision=1,
            previous=None,
            result=self.fixed,
            cohort=self.ranked,
            binding=self.link,
            orientation="vertical",
        )
        self.history = {}
        for step, number in zip(STEPS, (3, 3, 11, 12, 8, 8), strict=True):
            key = uuid4()
            wire = request(spec, step, key, self.history)
            self.history[step] = Completed(
                Intent(spec=spec, step=step, marker=key, wire=wire.digest),
                Receipt(native=number, version="b" * 64),
            )
        self.layout = self.history["layout"].intent
        self.draft = self.history["draft"].intent
        self.row = ("layout", self.layout.wire, self.draft.marker, 8, True, [11, 12], "b" * 64)

    def test_control_migrations_are_registered_once_in_order(self):
        present = tuple(
            str(path.relative_to(ROOT)) for path in sorted((ROOT / "db").glob("[0-9][0-9][0-9]_*.sql"))
        )
        self.assertEqual(MIGRATIONS[CONTROL], present)

    def test_review_rejects_unbound_targets_even_with_a_matching_digest(self):
        actor = Mock()
        actor.allows.return_value = True
        completed = {}
        for step, entry in self.history.items():
            intent = entry.intent
            wire = request(intent.spec, step, intent.marker, completed)
            self.assertTrue(review.draft(actor, intent, wire, completed))
            for changed in (
                replace(wire, method="DELETE"),
                replace(wire, path=wire.path + "?share=true"),
                replace(wire, body=b'{"published":true}'),
            ):
                altered = intent.model_copy(update={"wire": changed.digest})
                self.assertFalse(review.draft(actor, altered, changed, completed))
            completed[step] = entry

    def test_mode_isolated_to_disposable_project(self):
        with patch.dict(os.environ, clear=True):
            self.assertIsNone(mode())
            os.environ.update(
                KESTREL_DASHBOARDS="disposable",
                KESTREL_DATA_CLASS="synthetic_only",
                KESTREL_RUNTIME="compose_synthetic",
                KESTREL_DRAFT_PROJECT="kestrel-qa-" + "b" * 16,
            )
            self.assertIsNotNone(mode())
            for key in list(os.environ):
                with patch.dict(os.environ, {key: "other"}), self.assertRaises(RuntimeError):
                    mode()

    def test_no_authority_from_api_or_untrusted_payload(self):
        def raw(**kw):
            return Call(policy=uuid4(), **kw).model_dump_json().encode() + b"\n"

        marker = self.draft.marker
        issue = raw(verb="issue", marker=marker, lease=uuid4())
        self.assertEqual(read_request(11002, issue).marker, marker)
        for uid in (0, 1000, 11001, 11003):
            with self.assertRaises(PermissionError):
                read_request(uid, issue)
        for data in (
            issue[:-1],
            issue + b" " * 1025 + b"\n",
            raw(verb="observe"),
            raw(verb="binding", marker=marker),
            raw(verb="verify", marker=marker, lease=uuid4()),
            raw(verb="issue", marker=marker),
        ):
            with self.assertRaises(PermissionError):
                read_request(11002, data)
        with self.assertRaises(ValidationError):
            read_request(11002, issue[:-2] + b',"sql":"unexpected"}\n')
        self.assertEqual(read_request(11001, raw(verb="binding")).verb, "binding")
        with self.assertRaises(PermissionError):
            read_request(11001, raw(verb="observe", marker=marker))

    def test_registered_pair_and_grant_must_be_unique(self):
        db = Mock()
        rows = db.execute.return_value.fetchall
        row = (1, 3, self.link.instance, self.link.source, self.ranked, self.fixed)
        rows.return_value = [row]
        self.assertEqual(active(db), (self.link, self.ranked, self.fixed))
        for invalid in ([], [row, row]):
            rows.return_value = invalid
            with self.assertRaises(PermissionError):
                active(db)

    def test_permit_expires_and_is_withdrawn_on_loss(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, KESTREL_DRAFT_PROJECT="fixture"),
        ):
            dest = Path(directory) / "current"
            with patch.object(board_bi, "PERMIT", dest):
                with self.assertRaises(Pending), permit(self.layout, self.history):
                    data = json.loads(dest.read_bytes())
                    self.assertLessEqual(data["expires"] - time(), 6)
                    self.assertGreater(data["expires"], time())
                    self.assertEqual(data["wire"], self.layout.wire)
                    self.assertEqual(data["target"], str(self.draft.marker))
                    self.assertEqual(dest.stat().st_mode & 0o777, 0o640)
                    raise Pending
                self.assertFalse(dest.exists())

    def test_witness_rejects_duplicates_and_ownership_or_link_changes(self):
        db = Mock()
        rows = db.execute.return_value.fetchall
        rows.return_value = [self.row]
        self.assertEqual(witness(db, self.layout, self.history), self.history["layout"].receipt)
        for invalid in ([], [self.row, self.row]):
            rows.return_value = invalid
            with self.assertRaises(Pending):
                witness(db, self.layout, self.history)
        for i, other in enumerate(("draft", "c" * 64, uuid4(), 9, False, [11, 12, 13])):
            rows.return_value = [(*self.row[:i], other, *self.row[i + 1 :])]
            with self.assertRaises(Conflict):
                witness(db, self.layout, self.history)

    def test_reject_shared_tile_or_changed_layout(self):
        intent = self.history["chart_bar"].intent
        record = Tile(intent.marker, 3, 1, "bar").body | dict(
            id=11, owners=[{"id": 1}], dashboards=[{"id": 8}], is_managed_externally=False
        )
        match_chart(record, intent, 11, self.history, True)
        for changed in (
            dict(params="{}"),
            dict(dashboards=[{"id": 8}, {"id": 9}]),
            dict(dashboards=[]),
            dict(dashboards=[{"id": 7}]),
        ):
            with self.assertRaises(Conflict):
                match_chart(record | changed, intent, 11, self.history, True)
        dashboard = dict(
            id=8,
            uuid=str(self.draft.marker),
            slug="kestrel-" + self.draft.marker.hex,
            dashboard_title=TITLE,
            roles=[],
            owners=[{"id": 1}],
            published=False,
            position_json=json.dumps(positions(self.layout.marker, self.history)),
        )
        match_dashboard(dashboard, self.layout, 8, self.history)
        for changed in (
            dict(slug="copy"),
            dict(uuid=str(uuid4())),
            dict(owners=[]),
            dict(published=True),
            dict(roles=[{"id": 1}]),
            dict(position_json="{}"),
        ):
            with self.assertRaises(Conflict):
                match_dashboard(dashboard | changed, self.layout, 8, self.history)

    def test_local_admission_waits_only_before_a_connection_exists(self):
        from psycopg import Connection, OperationalError

        from src.kestrel.store import LocalAdmission

        full = OperationalError("too many connections for role")
        with (
            patch("src.kestrel.store.sleep") as pause,
            patch.object(Connection, "connect", side_effect=[full, full, "open"]) as start,
        ):
            self.assertEqual(LocalAdmission.connect(), "open")
            self.assertEqual(start.call_count, 3)
            self.assertEqual(pause.call_count, 2)
        with (
            patch("src.kestrel.store.sleep"),
            patch.object(Connection, "connect", side_effect=full) as start,
        ):
            with self.assertRaises(OperationalError):
                LocalAdmission.connect()
            self.assertEqual(start.call_count, 5)
        with patch.object(Connection, "connect", side_effect=OperationalError("access denied")) as start:
            with self.assertRaises(OperationalError):
                LocalAdmission.connect()
            self.assertEqual(start.call_count, 1)

    def test_server_checks_permit_before_admission(self):
        import runpy
        import sys
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        run = runpy.run_path
        profile = {"BASE": {"prepare": None}, "refuse": None}
        with patch("runpy.run_path", return_value=profile):
            gate = run("deploy/docker/superset/revision_profile.py")["approved"]
        app = MagicMock()
        wire = request(self.draft.spec, self.draft.step, self.draft.marker, {})
        env = dict(PATH_INFO=wire.path, REQUEST_METHOD=wire.method)
        pg = MagicMock()
        pg.connect.return_value.cursor.return_value.__enter__.return_value.fetchone.return_value = (
            True,
        )
        jwt = MagicMock()
        jwt.get_jwt_identity.return_value = "1"
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, KESTREL_DRAFT_PROJECT="fixture"),
            patch.dict(sys.modules, {"psycopg2": pg, "flask_jwt_extended": jwt}),
        ):
            dest = Path(directory) / "current"
            info = SimpleNamespace(st_mode=0o100640, st_uid=11001, st_size=512)
            with (
                patch.object(board_bi, "PERMIT", dest),
                patch.dict(gate.__globals__, {"PERMIT": dest}),
                patch("os.fstat", return_value=info),
                permit(self.draft, {}),
            ):
                self.assertTrue(gate(app, env, wire.body, 3))
                for offset in (-11, 12):
                    with patch.dict(gate.__globals__, {"time": lambda: time() + offset}):
                        self.assertFalse(gate(app, env, wire.body, 3))
                self.assertFalse(gate(app, env, wire.body + b" ", 3))
                jwt.get_jwt_identity.return_value = "2"
                self.assertFalse(gate(app, env, wire.body, 3))
                self.assertEqual(pg.connect.call_count, 1)
