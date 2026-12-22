"""Public snapshot privacy and metric reconciliation."""
import tempfile
import unittest
from pathlib import Path
from fdp import platform, powerbi, web_demo
from test_incremental import fixture_config, make_snapshot

class WebDemoTests(unittest.TestCase):
    def test_summary_only_and_pinned_totals(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            cfg=fixture_config()
            platform.run(root/"warehouse",make_snapshot(root/"raw",cfg,[1]),cfg,offline=True)
            data=root/"data"
            powerbi.export_data(root/"warehouse",data)
            result=web_demo.make_demo(data,root/"index.html")
            sc=result["scopes"]["all"]
            self.assertEqual(sc["overall"]["matches"],1)
            self.assertEqual(sc["overall"]["goals"],1)
            self.assertAlmostEqual(sc["overall"]["xg"],.2)
            self.assertEqual(sum(r["matches"] for r in sc["stage"]),1)
            self.assertTrue(all(len(rows)<=12 for rows in sc["players"].values()))
            html=(root/"index.html").read_text()
            for field in ('"match_id"','"player_id"','"team_id"','"run_id"','"fixture"'):
                self.assertNotIn(field,html)
            self.assertIn("StatsBomb Open Data",html)
            self.assertNotIn("__PAYLOAD__",html)
    def test_scopes_and_rankings_real_snapshot(self):
        import json
        root=web_demo.ROOT
        # The public document is generated, self-contained, and checked even without private CSVs.
        html=(root/"docs/index.html").read_text()
        payload=json.loads(html.split('<script type="application/json" id="payload">')[1].split('</script>')[0])
        scopes=payload["scopes"]
        all_=scopes["all"]["overall"]
        self.assertEqual((all_["matches"],all_["goals"],all_["shots"]),(115,289,2769))
        self.assertAlmostEqual(all_["xg"],276.712512)
        for k in ("matches","goals","shots","passes_attempted","passes_completed","pressures"):
            self.assertEqual(sum(scopes[s]["overall"][k] for s in payload["tournaments"]),all_[k])
        for s in scopes.values():
            self.assertEqual(sum(r["matches"] for r in s["stage"]),s["overall"]["matches"])
            self.assertEqual(sum(r["goals"] for r in s["teams"]),s["overall"]["goals"])
            for metric,rows in s["players"].items():
                self.assertLessEqual(len(rows),12)
                self.assertEqual([r[metric] for r in rows],sorted((r[metric] for r in rows),reverse=True))
        self.assertEqual(payload["operations"]["checks_passed"],29)
        self.assertEqual(payload["operations"]["source_events"],422561)
