"""Tests for persistent lane session manifests."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import contextlib
import io
import unittest
from unittest import mock

import cli
from core import lane_session
from core import lanes


class LaneSessionTests(unittest.TestCase):
    def _session(self, tmp: str) -> lane_session.LaneSession:
        plan = lanes.plan_lanes(
            "Implement HRM attendance approval workflow with tests",
            project_name="hrm",
        )
        packet_paths = lanes.write_lane_packets(plan, runs_dir=Path(tmp) / "runs")
        return lane_session.create_session(
            plan,
            packet_paths,
            sessions_dir=Path(tmp) / "sessions",
            charter_required=True,
            charter_status="draft",
        )

    def test_manifest_creation_saves_lane_defaults_packets_and_hints(self) -> None:
        with TemporaryDirectory() as tmp:
            session = self._session(tmp)
            manifest = Path(tmp) / "sessions" / f"{session.session_id}.json"

            self.assertTrue(manifest.exists())
            statuses = {lane.lane_id: lane.status for lane in session.lanes}
            self.assertEqual(statuses["codex_implementation"], "pending")
            self.assertEqual(statuses["gemini_docs_memory"], "pending")
            self.assertEqual(statuses["gemini_review"], "blocked")
            for lane in session.lanes:
                self.assertTrue(lane.packet_path)
                self.assertTrue(lane.run_command_hint)
            review_lane = next(
                lane for lane in session.lanes if lane.lane_id == "gemini_review"
            )
            self.assertEqual(review_lane.dependencies, ("codex_implementation",))

    def test_run_command_marks_lane_running_without_launching_agent(self) -> None:
        with TemporaryDirectory() as tmp:
            session = self._session(tmp)
            sessions_dir = Path(tmp) / "sessions"

            with mock.patch.object(cli.lane_session, "SESSIONS_DIR", sessions_dir):
                with contextlib.redirect_stdout(io.StringIO()):
                    result = cli._handle_lanes_run("gemini", session.session_id)

            reloaded = lane_session.load_session(
                session.session_id,
                sessions_dir=sessions_dir,
            )
            docs_lane = next(
                lane for lane in reloaded.lanes if lane.lane_id == "gemini_docs_memory"
            )
            self.assertEqual(result, 0)
            self.assertEqual(docs_lane.status, "running")

    def test_implementation_lane_blocked_before_charter_approval(self) -> None:
        with TemporaryDirectory() as tmp:
            session = self._session(tmp)
            sessions_dir = Path(tmp) / "sessions"

            with mock.patch.object(cli.lane_session, "SESSIONS_DIR", sessions_dir):
                with contextlib.redirect_stdout(io.StringIO()):
                    result = cli._handle_lanes_run("codex", session.session_id)

            reloaded = lane_session.load_session(
                session.session_id,
                sessions_dir=sessions_dir,
            )
            codex_lane = next(
                lane for lane in reloaded.lanes if lane.lane_id == "codex_implementation"
            )
            self.assertEqual(result, 1)
            self.assertEqual(codex_lane.status, "pending")


if __name__ == "__main__":
    unittest.main()
