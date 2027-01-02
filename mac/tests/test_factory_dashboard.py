import datetime as dt
import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "factory_dashboard", Path(__file__).resolve().parents[1] / "factory-dashboard" / "dashboard.py"
)
dashboard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dashboard)


class FactoryDashboardTests(unittest.TestCase):
    def test_top_navigation_stays_consistent_and_audit_report_returns_to_index(self):
        with TemporaryDirectory() as temporary, patch.object(dashboard, "STATE", Path(temporary)):
            report = Path(temporary) / "nightly-audit" / "reports" / "2027-01-01" / "SUMMARY.md"
            report.parent.mkdir(parents=True)
            report.write_text("# Nightly summary", encoding="utf-8")
            pages = (
                (dashboard.page("OneTrick", "", pipeline=True), "/"),
                (dashboard.page("Jobs", "", section="jobs"), "/jobs"),
                (dashboard.audits_page(), "/audits"),
                (dashboard.audit_page("2027-01-01"), "/audits"),
            )
            for html, current in pages:
                navigation = html.split('<nav aria-label="Factory navigation">', 1)[1].split("</nav>", 1)[0]
                self.assertEqual(navigation.replace(' aria-current="page"', ''),
                                 '<a href="/">Pipeline</a><a href="/jobs">Jobs</a><a href="/audits">Audits</a>')
                self.assertIn(f'href="{current}" aria-current="page"', navigation)
            self.assertIn('href="/audit/2027-01-01"', pages[2][0])
            self.assertIn('class="back" href="/audits"', pages[3][0])

    def test_review_outcomes_and_needs_you_use_observed_records_and_source_links(self):
        ready = {"key": "github:oneTrickUI#1", "title": "OT-1 Compare", "head_sha": "current",
                 "url": "https://github.com/Shannor/OneTrickUI/pull/1"}
        held = {"key": "github:oneTrickUI#2", "title": "OT-2 Merge", "head_sha": "current"}
        changes = {"key": "github:oneTrickUI#3", "title": "OT-3 Fix", "changes_requested": True,
                   "url": "https://github.com/Shannor/OneTrickUI/pull/3"}
        snapshot = {"human_review": [
            {"id": "OT-2", "summary": "Duplicate handoff"},
            {"id": "EX-4", "summary": "Confirm import", "url": "https://example.atlassian.net/browse/EX-4"},
        ]}
        reviews = {ready["key"]: {"head_sha": "current", "verdict": "Approve"}}
        groups = dashboard.pipeline_rows(
            snapshot, [], [ready, held, changes], reviews, None, dt.datetime.now(dt.timezone.utc),
            handoffs={held["key"]: {"status": "held", "reason": "Choose the target <build>"}},
        )
        with patch.object(dashboard, "load_activity", return_value=(groups, "Jan 01 · 10:00")):
            html = dashboard.pipeline_workspace(None, "fix", snapshot, [])
        activity = html.split('id="activity"', 1)[1].split('id="your-review"', 1)[0]
        needs_you = html.split('id="your-review"', 1)[1].split('id="factory-health"', 1)[0]
        self.assertIn('<h2>Needs you</h2><span class="count">4</span>', needs_you)
        self.assertIn('href="https://github.com/Shannor/OneTrickUI/pull/1"', needs_you)
        self.assertIn('href="https://example.atlassian.net/browse/EX-4"', needs_you)
        self.assertIn("Choose the target &lt;build&gt;", needs_you)
        self.assertNotIn("Duplicate handoff", html)
        self.assertIn('href="https://github.com/Shannor/OneTrickUI/pull/3"', needs_you)
        self.assertIn('href="/?phase=fix" aria-current="true"', html)
        self.assertIn('href="/?phase=signoff"', html)
        self.assertIn('<h2>Fix</h2>', activity)
        self.assertIn("OT-3 Fix", activity)
        self.assertNotIn("OT-1 Compare", activity)
        self.assertNotIn("Confirm import", activity)
        signoff = dashboard.activity_panel(groups, "signoff")
        self.assertIn("OT-1 Compare", signoff)
        self.assertNotIn("OT-3 Fix", signoff)

    def test_project_scope_keeps_selected_stage_and_links_to_all_projects(self):
        html = dashboard.pipeline_intro("eventx", "pr")
        self.assertIn('href="/?phase=pr">All projects', html)
        self.assertIn('href="/eventx?phase=pr" aria-current="page">EventX', html)
        self.assertIn('href="/onetrick?phase=pr">OneTrick', html)

    def test_long_pickup_handoff_surfaces_the_question_in_both_panels(self):
        summary = "**Importance: Important**\n\n**Question:** Which records belong in the view?\n\n**Options:** Keep or hide."
        groups = {"Needs human review": [
            ("OT-18", summary, "Jan 01 · 23:29", "https://gruntt.youtrack.cloud/issue/OT-18", None, None),
        ]}
        for html in (dashboard.review_priority(groups), dashboard.activity_panel(groups, "human")):
            self.assertIn("Which records belong in the view?", html)
            self.assertIn('href="https://gruntt.youtrack.cloud/issue/OT-18"', html)
            self.assertNotIn("Keep or hide", html)


if __name__ == "__main__":
    unittest.main()
