import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from factory_pipeline import filter_snapshot_for_project, pipeline_rows, review_stage


class FactoryPipelineTests(unittest.TestCase):
    def test_human_hold_appears_only_in_human_review_even_if_github_requests_changes(self):
        now = dt.datetime(2026, 12, 30, 23, 40, tzinfo=dt.timezone.utc)
        held_key = "github:oneTrickUI#170"
        agent_key = "github:oneTrickUI#171"
        hold = {held_key: {"status": "held", "reason": "Which behavior should we keep?"}}
        base = {"head_sha": "current", "last_change_request_at": "2026-12-30T23:12:26Z"}
        agent = dict(base, key=agent_key, changes_requested=True)
        for native_request in (True, False):
            held = dict(base, key=held_key, changes_requested=native_request)
            groups = pipeline_rows({}, [], [held, agent], {}, None, now, handoffs=hold)
            self.assertEqual([row[-1] for row in groups["Needs human review"]], ["oneTrickUI#170"])
            self.assertEqual([row[-1] for row in groups["Changes requested"]], ["oneTrickUI#171"])
            self.assertNotIn("Recent change requests", groups)

    def test_change_requests_stay_distinct_from_approvals_and_human_handoffs(self):
        pr = {"key": "github:oneTrick#42", "head_sha": "current"}
        approved = {"head_sha": "current", "verdict": "Approve", "status": "reviewed"}
        self.assertEqual(review_stage(pr, approved, None)[0], "Ready for sign-off")
        self.assertEqual(review_stage(dict(pr, changes_requested=True), approved, None)[0], "Changes requested")
        self.assertEqual(review_stage(pr, dict(approved, verdict="Request changes"), None)[0], "Changes requested")
        self.assertEqual(review_stage(pr, dict(approved, human_review_required=True), None)[0], "Needs human review")
        self.assertEqual(review_stage(dict(pr, reason="ci-failed"), approved, None)[0], "Waiting for CI")
        self.assertEqual(review_stage(pr, dict(approved, status="review_complete"), None)[0], "PR open")

    def test_failed_final_review_and_explicit_question_go_to_different_human_queues(self):
        pr = {"key": "github:oneTrick#42", "head_sha": "current", "changes_requested": True}
        review = {"head_sha": "current", "verdict": "Request changes", "handed_off": True}
        hold = {"status": "held", "source": "review", "reason": "Fix the remaining regression"}
        self.assertEqual(review_stage(pr, review, None, hold), ("Needs human fix", hold["reason"]))
        self.assertEqual(review_stage(pr, review, None)[0], "Needs human fix")
        self.assertEqual(review_stage(pr, dict(review, human_review_required=True), None, hold)[0], "Needs human review")
        self.assertEqual(review_stage(pr, review, None, dict(hold, source="auto-fix"))[0], "Needs human review")
        self.assertEqual(review_stage(dict(pr, head_sha="new"), review, None, hold)[0], "Needs human review")

    def test_pickup_lock_only_marks_latest_attempt_active(self):
        now = dt.datetime(2026, 12, 30, 18, tzinfo=dt.timezone.utc)
        earlier = (now - dt.timedelta(minutes=2)).isoformat()
        pickup = {
            "OT-1": {"status": "in_progress", "started_at": earlier},
            "OT-2": {"status": "in_progress", "started_at": now.isoformat()},
            "OT-3": {"status": "opened_pr", "finished_at": earlier, "pr_url": "https://example.test/pull/3"},
            "OT-4": {"status": "failed", "finished_at": earlier},
        }
        groups = pipeline_rows({}, [], [], {}, None, now, pickup=pickup, pickup_locked=True)
        self.assertEqual([row[0] for row in groups["Agent working"]], ["OT-2"])
        self.assertEqual([row[0] for row in groups["Pickup interrupted"]], ["OT-1"])
        self.assertEqual([row[0] for row in groups["PR open"]], ["OT-3"])
        self.assertEqual([row[0] for row in groups["Pickup failed"]], ["OT-4"])

        refreshed = pipeline_rows({}, [], [], {}, None, now, pickup=pickup, cached_at=now.timestamp())
        self.assertNotIn("PR open", refreshed)
        self.assertNotIn("Agent working", refreshed)

        trees = [(now.isoformat(), "onetrick/abc123def456", {"ticket_id": "OT-3", "stages": {"preflight": {}}})]
        after_merge = pipeline_rows({}, trees, [], {}, None, now, pickup=pickup, cached_at=now.timestamp())
        self.assertNotIn("Harness started", after_merge)

    def test_recent_cleared_request_stays_visible_without_active_request(self):
        now = dt.datetime(2026, 12, 30, 23, 40, tzinfo=dt.timezone.utc)
        pr = {
            "key": "github:oneTrickUI#169", "title": "OT-166 Gear differences",
            "head_sha": "new", "last_change_request_at": "2026-12-30T23:12:26Z",
        }
        reviews = {pr["key"]: {"head_sha": "new", "verdict": "Approve", "status": "reviewed"}}
        groups = pipeline_rows({}, [], [pr], reviews, None, now)
        self.assertIn("Ready for sign-off", groups)
        self.assertNotIn("Changes requested", groups)
        self.assertEqual(groups["Recent change requests"][0][-1], "oneTrickUI#169")

    def test_pickup_tracks_concurrent_project_locks_independently(self):
        now = dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc)
        pickup = {
            ticket: {"status": "in_progress", "started_at": (now - dt.timedelta(minutes=age)).isoformat()}
            for ticket, age in (("OT-1", 5), ("OT-2", 3), ("EX-3", 2), ("GTT-4", 1))
        }
        groups = pipeline_rows({}, [], [], {}, None, now, pickup=pickup, pickup_locked_projects=("OT", "EX"))
        self.assertEqual([row[0] for row in groups["Agent working"]], ["OT-2", "EX-3"])
        self.assertEqual([row[0] for row in groups["Pickup interrupted"]], ["OT-1", "GTT-4"])

    def test_pr_observation_supersedes_pickup_outcome(self):
        now = dt.datetime(2026, 12, 30, 18, tzinfo=dt.timezone.utc)
        queue = [{"key": "github:oneTrick#1", "title": "OT-1 Example", "is_draft": True}]
        pickup = {"OT-1": {"status": "opened_pr", "finished_at": now.isoformat(), "pr_url": "https://example.test/pull/1"}}
        groups = pipeline_rows({}, [], queue, {}, None, now, pickup=pickup)
        self.assertEqual(list(groups), ["Draft PR"])

    def test_ready_item_reports_pickup_hold_reasons(self):
        now = dt.datetime(2026, 12, 30, 18, tzinfo=dt.timezone.utc)
        snapshot = {
            "active": [
                {"id": "OT-162", "url": "https://gruntt.youtrack.cloud/issue/OT-162"},
                {"id": "OT-212", "url": "https://gruntt.youtrack.cloud/issue/OT-212"},
                {"id": "OT-213", "url": "https://gruntt.youtrack.cloud/issue/OT-213"},
            ],
            "ready": [
                {"id": "OT-167", "summary": "Enable similarity", "subsystem": "Full-Stack", "url": "https://gruntt.youtrack.cloud/issue/OT-167"},
            ],
        }
        policy = {"max_active_tickets": 2, "allow_subsystems": ["Backend", "UI"]}
        groups = pipeline_rows(snapshot, [], [], {}, None, now, pickup_policy=policy)
        ticket, _, detail, _, _, _ = groups["Ready for pickup"][0]
        self.assertEqual(ticket, "OT-167")
        self.assertIn("Active cap full (3/2): OT-162, OT-212, OT-213", detail)
        self.assertIn("Subsystem Full-Stack not auto-picked (allowed: Backend, UI)", detail)

        with_epic = dict(snapshot, focus_epics=[{"id": "OT-162"}])
        groups = pipeline_rows(with_epic, [], [], {}, None, now, pickup_policy=policy)
        _, _, detail, _, _, _ = groups["Ready for pickup"][0]
        self.assertIn("Active cap full (2/2): OT-212, OT-213", detail)
        self.assertNotIn("OT-162", detail)

    def test_active_fix_appears_in_agent_working(self):
        now = dt.datetime(2026, 12, 30, 18, tzinfo=dt.timezone.utc)
        active_fix = {"key": "github:oneTrickUI#170", "threads": 3, "title": "[OT-212]: Move merged sources"}
        queue = [{"key": "github:oneTrickUI#170", "url": "https://github.com/Shannor/OneTrickUI/pull/170",
                  "source_branch": "refactor/ot-212", "changes_requested": True}]
        groups = pipeline_rows({}, [], queue, {}, None, now, active_fix=active_fix)
        ticket, title, detail, url, _, label = groups["Agent working"][0]
        self.assertEqual(ticket, "OT-212")
        self.assertEqual(detail, "Auto-fixing 3 thread(s)")
        self.assertEqual(url, "https://github.com/Shannor/OneTrickUI/pull/170")
        self.assertEqual(label, "oneTrickUI#170")
        self.assertNotIn("Changes requested", groups)

    def test_filter_snapshot_for_project_separates_ot_and_13t(self):
        snapshot = {
            "active": [{"id": "OT-162"}, {"id": "13T-20"}],
            "ready": [{"id": "13T-1"}, {"id": "OT-200"}],
            "human_review": [{"id": "13T-5"}, {"id": "OT-201"}],
            "blocked": [{"id": "13T-6"}],
            "focus_epics": [{"id": "OT-162"}],
            "needs_detail": [{"id": "13T-9"}],
        }
        ot = filter_snapshot_for_project(snapshot, "onetrick")
        self.assertEqual([i["id"] for i in ot["active"]], ["OT-162"])
        self.assertEqual([i["id"] for i in ot["ready"]], ["OT-200"])
        self.assertEqual([i["id"] for i in ot["human_review"]], ["OT-201"])
        self.assertEqual(ot["blocked"], [])
        self.assertEqual(ot["needs_detail"], [])

        t13 = filter_snapshot_for_project(snapshot, "13tenants")
        self.assertEqual([i["id"] for i in t13["active"]], ["13T-20"])
        self.assertEqual([i["id"] for i in t13["ready"]], ["13T-1"])
        self.assertEqual([i["id"] for i in t13["human_review"]], ["13T-5"])
        self.assertEqual([i["id"] for i in t13["blocked"]], ["13T-6"])
        self.assertEqual(t13["focus_epics"], [])

        self.assertEqual(filter_snapshot_for_project(snapshot, "eventx"), {})

    def test_reviewed_pr_suppresses_older_harness_started_entry(self):
        now = dt.datetime(2027, 1, 2, 2, 45, tzinfo=dt.timezone.utc)
        trees = [
            ("2027-01-02T02:11:47+00:00", "eventx-ui/ex483", {"ticket_id": "EX-483", "branch": "test/EX-483", "stages": {"preflight": {"status": "pass"}}}),
            ("2027-01-02T02:30:00+00:00", "eventx-ui/ex484", {"ticket_id": "EX-484", "branch": "feat/EX-484", "stages": {"preflight": {"status": "pass"}}}),
        ]
        reviews = {
            "bitbucket:webapp#431": {
                "title": "EX-483: Verify organizer-wide tag quota usage in scoped views",
                "reviewed_at": "2027-01-02T02:16:55.109740+00:00",
                "verdict": "Approve with comments",
            },
            "bitbucket:webapp#432": {
                "title": "EX-484: Earlier review before resumed work",
                "reviewed_at": "2027-01-02T02:00:00+00:00",
                "verdict": "Approve with comments",
            },
        }
        groups = pipeline_rows({}, trees, [], reviews, None, now)
        self.assertEqual([row[0] for row in groups["Harness started"]], ["EX-484"])
