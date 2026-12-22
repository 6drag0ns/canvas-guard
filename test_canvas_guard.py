import copy
import subprocess
import sys
import unittest
from canvas_guard import audit, load

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.before = load("examples/before.json")
        self.fixed = load("examples/fixed.json")
        self.broken = load("examples/after.json")
        self.pages = [("annotations", load("examples/annotations.json"))]
    def test_compatible_versions(self):
        self.assertEqual(audit(self.before, self.fixed, self.pages)["findings"], [])
    def test_removed_canvas_and_external_note(self):
        out = audit(self.before, self.broken, self.pages)
        self.assertEqual({x["code"] for x in out["findings"]}, {"canvas_id_missing", "annotation_target_lost"})
        self.assertEqual(len(out["added"]), 1)
    def test_legacy_fragment_target(self):
        cid = self.fixed["items"][1]["id"]
        page = {"resources":[{"on":cid+"#xywh=1,2,3,4","@id":"note"}]}
        self.assertTrue(any(x["code"] == "annotation_target_lost" for x in audit(self.before,self.broken,[("legacy",page)])["findings"]))
    def test_reorder_and_resize(self):
        after = copy.deepcopy(self.fixed)
        after["items"].reverse()
        after["items"][0]["width"] = 400
        self.assertEqual({x["code"] for x in audit(self.before, after)["findings"]},
                         {"retained_canvases_reordered", "canvas_coordinate_space_changed"})
    def test_invalid(self):
        self.fixed["items"].append(self.fixed["items"][0])
        with self.assertRaises(ValueError):
            audit(self.before,self.fixed)
    def test_nested_range_canvas_link_lost_with_page_retained(self):
        old = copy.deepcopy(self.fixed)
        new = copy.deepcopy(self.fixed)
        cid = old["items"][0]["id"]
        chapter = "https://archive.example/range/chapter"
        old["structures"] = [{"id": "https://archive.example/range/index", "type": "Range", "items": [
            {"id": chapter, "type": "Range", "items": [{"id": cid, "type": "Canvas"}]}]}]
        new["structures"] = [{"id": chapter, "type": "Range", "items": []}]
        self.assertEqual(audit(old, new)["findings"], [
            {"severity": "review", "code": "range_canvas_link_lost", "range": chapter, "canvas": cid}])
    def test_retained_range_with_v2_to_v3_fragment_target(self):
        cid = self.fixed["items"][0]["id"]
        rid = "https://archive.example/range/section"
        self.before["structures"] = [{"@id": rid, "@type": "sc:Range", "canvases": [cid + "#xywh=2,4,6,8"]}]
        self.fixed["structures"] = [{"id": rid, "type": "Range", "items": [
            {"type": "SpecificResource", "source": {"id": cid, "type": "Canvas"},
             "selector": {"type": "FragmentSelector", "value": "xywh=2,4,6,8"}}]}]
        self.assertEqual(audit(self.before, self.fixed)["findings"], [])
    def test_range_alias_duplicate_and_already_missing_canvas(self):
        cid = self.fixed["items"][1]["id"]
        rid = "https://archive.example/range/section"
        self.fixed["structures"] = [
            {"id": rid, "type": "Range"},
            {"id": rid, "type": "Range", "items": [
                {"id": cid, "type": "Canvas"},
                {"id": "https://archive.example/external", "type": "Canvas"}]}]
        self.assertEqual([x["code"] for x in audit(self.fixed, self.broken)["findings"]],
                         ["canvas_id_missing"])
    def test_local_opening_canvas_changed(self):
        old = load("examples/opening-before.json")
        new = load("examples/opening-after.json")
        blank, content = (item["id"] for item in new["items"])
        finding = {"severity": "review", "code": "opening_canvas_changed",
                   "before": content, "after": blank}
        self.assertEqual(audit(old, new)["findings"], [finding])
        new["start"] = {"id": blank, "type": "Canvas"}
        self.assertEqual(audit(old, new)["findings"], [finding])
        new["start"]["id"] = content
        self.assertEqual(audit(old, new)["findings"], [])
        del old["sequences"][0]["startCanvas"]
        self.assertEqual(audit(old, new)["findings"], [{**finding, "before": blank, "after": content}])
        new["start"]["id"] = blank
        self.assertEqual(audit(old, new)["findings"], [])

    def test_unsupported_opening_canvas_not_guessed(self):
        old = load("examples/opening-before.json")
        new = load("examples/opening-after.json")
        blank = new["items"][0]["id"]
        for unsupported in (
            {"type": "SpecificResource", "source": {"id": blank, "type": "Canvas"},
             "selector": {"type": "PointSelector", "t": 1}},
            {"id": blank, "type": "Range"},
            {"id": blank + "#t=1", "type": "Canvas"},
            {"id": "https://archive.example/other", "type": "Canvas"},
            {"id": [], "type": "Canvas"},
            None,
        ):
            with self.subTest(unsupported=unsupported):
                new["start"] = unsupported
                self.assertEqual(audit(old, new)["findings"], [])
        del new["start"]
        old["sequences"][0]["startCanvas"] += "#t=1"
        self.assertEqual(audit(old, new)["findings"], [])

    def test_opening_canvas_cli_policy(self):
        for flags, code in (([], 0), (["--strict"], 1)):
            p = subprocess.run(
                [sys.executable, "canvas_guard.py", "examples/opening-before.json",
                 "examples/opening-after.json", "--json", *flags],
                capture_output=True, text=True)
            self.assertEqual(p.returncode, code, (p.stdout, p.stderr))
            self.assertIn('"code": "opening_canvas_changed"', p.stdout)

    def test_cli_exit_codes(self):
        for name, code in [('after',1),('fixed',0),('unknown',2)]:
            p = subprocess.run([sys.executable,"canvas_guard.py","examples/before.json",f"examples/{name}.json",
                                "--annotations","examples/annotations.json","--json"],capture_output=True)
            self.assertEqual(p.returncode,code,(p.stdout,p.stderr))

if __name__ == "__main__":
    unittest.main()
