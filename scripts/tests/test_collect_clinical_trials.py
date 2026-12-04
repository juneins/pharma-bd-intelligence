import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import collect_clinical_trials as c  # noqa: E402

UNIVERSE = [
    {"company": "ExampleCo A", "aliases": [], "ctgov_sponsor_names": ["ExampleCo A Inc."]},
    {"company": "ExampleCo B", "aliases": ["ExampleCo B Pharma"], "ctgov_sponsor_names": []},
]


def study(nct, sponsor, cls, first, phases=None, ivs=(), conds=("Obesity",), status="RECRUITING"):
    design = {"phases": phases} if phases is not None else {}
    return {"protocolSection": {
        "identificationModule": {"nctId": nct, "briefTitle": f"Title {nct}"},
        "statusModule": {"overallStatus": status, "studyFirstPostDateStruct": {"date": first}} if first else {"overallStatus": status},
        "sponsorCollaboratorsModule": {"leadSponsor": {"name": sponsor, "class": cls}},
        "conditionsModule": {"conditions": list(conds)},
        "armsInterventionsModule": {"interventions": [{"type": t, "name": n} for t, n in ivs]},
        "designModule": design}}


PAGE1 = {"totalCount": 7, "studies": [
    study("NCT00000001", "ExampleCo A Inc.", "INDUSTRY", "2021-03-02", ["PHASE1", "PHASE2"],
          [("DRUG", "Examplatide"), ("DRUG", "Placebo"), ("DEVICE", "Pen Injector")]),
    study("NCT00000002", "ExampleCo A Inc.", "INDUSTRY", "2022-05-10", ["PHASE2", "PHASE3"],
          [("BIOLOGICAL", " EXAMPLATIDE "), ("DRUG", "Active Comparator: Semaglutide"), ("DRUG", "Examplatide")]),
    study("NCT00000003", "ExampleCo B Pharma", "INDUSTRY", "2023-01-15", ["PHASE1"], [("DRUG", "Bexamab")]),
], "nextPageToken": "TOKEN2"}
PAGE2 = {"studies": [
    study("NCT00000004", "ExampleCo B", "INDUSTRY", "2023-06-30", None, [("DRUG", "Bexamab")]),  # no phases
    study("NCT00000005", "Some University", "OTHER", "2022-01-01", ["PHASE4"], [("DRUG", "Examplatide")]),
    study("NCT00000001", "ExampleCo A Inc.", "INDUSTRY", "2021-03-02", ["PHASE2"], []),  # duplicate id
    study("NCT00000006", "ExampleCo A Inc.", "INDUSTRY", "2024-01-05", ["PHASE3"], [("DRUG", "Examplatide")]),
    study("NCT00000007", "ExampleCo A Inc.", "INDUSTRY", "2024-02", ["EARLY_PHASE1"], [("DRUG", "Examplatide")]),
    study("NCT00000008", "ExampleCo A Inc.", "INDUSTRY", None, ["PHASE1"], [("DRUG", "Examplatide")]),
]}


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def make_universe(d):
    p = os.path.join(d, "u.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(UNIVERSE, fh)
    return p


def write_raw(d):
    raw = os.path.join(d, "raw")
    os.makedirs(raw)
    # names chosen so natural sorting matters (page_10 after page_2)
    for name, page in (("page_2.json", PAGE2), ("page_1.json", PAGE1)):
        with open(os.path.join(raw, name), "w", encoding="utf-8") as fh:
            json.dump(page, fh)
    return raw


def run(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = c.main(argv)
    return rc, err.getvalue()


class TestHelpers(unittest.TestCase):
    def test_phase_token_rule(self):
        self.assertEqual(c.phase_token(["PHASE1", "PHASE2"]), "PHASE2")
        self.assertEqual(c.phase_token(["PHASE2", "PHASE3"]), "PHASE3")
        self.assertEqual(c.phase_token(["PHASE3"]), "PHASE3")
        self.assertEqual(c.phase_token(["EARLY_PHASE1"]), "EARLY_PHASE1")
        self.assertEqual(c.phase_token(["NA"]), "NA")
        self.assertIsNone(c.phase_token(None))
        self.assertIsNone(c.phase_token([]))

    def test_filter_advanced_and_params(self):
        self.assertEqual(c.build_filter_advanced("2024-01-05", "INDUSTRY"),
                         "AREA[LeadSponsorClass]INDUSTRY AND AREA[StudyFirstPostDate]RANGE[MIN,2024-01-04]")
        self.assertEqual(c.minus_one_day("2024-03-01"), "2024-02-29")
        self.assertEqual(c.build_filter_advanced(None, None), "")

    def test_partial_dates_padded_to_end(self):
        self.assertEqual(c.date_upper_bound("2024-02"), "2024-02-29")
        self.assertEqual(c.date_upper_bound("2023"), "2023-12-31")
        self.assertIsNone(c.date_upper_bound("garbage"))


class TestRawCollection(unittest.TestCase):
    def test_pagination_dedupe_before_and_aggregate(self):
        with tempfile.TemporaryDirectory() as d:
            raw, up = write_raw(d), make_universe(d)
            out, agg = os.path.join(d, "t.json"), os.path.join(d, "s.json")
            rc, err = run(["--from-raw", raw, "--universe", up, "--before", "2024-01-05",
                           "--out", out, "--aggregate", agg, "--retrieved", "2026-12-04"])
            self.assertEqual(rc, 0, err)
            trials = load(out)
            ids = [t["nct_id"] for t in trials["trials"]]
            # NCT6 posted on the cut date, NCT7 (2024-02), NCT8 (no date) excluded; dup removed
            self.assertEqual(ids, ["NCT00000001", "NCT00000002", "NCT00000003", "NCT00000004", "NCT00000005"])
            self.assertEqual(trials["meta"]["total"], 5)
            self.assertEqual(trials["meta"]["retrieved"], "2026-12-04")
            self.assertEqual(trials["meta"]["query"]["before"], "2024-01-05")
            by = {t["nct_id"]: t for t in trials["trials"]}
            self.assertEqual(by["NCT00000001"]["company"], "ExampleCo A")
            self.assertEqual(by["NCT00000001"]["phase"], "PHASE2")
            self.assertEqual(by["NCT00000002"]["phase"], "PHASE3")
            self.assertIsNone(by["NCT00000004"]["phase"])
            self.assertIsNone(by["NCT00000005"]["company"])
            self.assertEqual(by["NCT00000003"]["company"], "ExampleCo B")
            self.assertEqual(set(by["NCT00000001"]),
                             {"nct_id", "sponsor_raw", "company", "sponsor_class", "phase", "status",
                              "first_posted", "interventions", "conditions", "title"})
            snap = load(agg)
            self.assertEqual(set(snap["companies"]), {"ExampleCo A", "ExampleCo B"})
            a = snap["companies"]["ExampleCo A"]
            self.assertEqual(a["total_trials"], 2)
            self.assertEqual(a["by_year_phase"], {"2021": {"PHASE2": 1}, "2022": {"PHASE3": 1}})
            self.assertEqual(a["interventions"], [
                {"name": "examplatide", "max_phase": "PHASE3", "first_seen": "2021-03-02",
                 "last_seen": "2022-05-10", "n_trials": 2}])  # device, placebo, comparator dropped; deduped in-trial
            b = snap["companies"]["ExampleCo B"]
            self.assertEqual(b["total_trials"], 2)
            self.assertEqual(b["by_year_phase"], {"2023": {"NA": 1, "PHASE1": 1}})
            self.assertEqual(b["interventions"][0]["name"], "bexamab")
            self.assertEqual(b["interventions"][0]["n_trials"], 2)
            self.assertEqual(b["interventions"][0]["max_phase"], "PHASE1")
            self.assertEqual(snap["meta"]["condition_query"], None)
            self.assertIn("before 2024-01-05", snap["meta"]["method"])

    def test_sponsor_class_filter_and_no_before(self):
        with tempfile.TemporaryDirectory() as d:
            raw, up = write_raw(d), make_universe(d)
            out = os.path.join(d, "t.json")
            rc, _ = run(["--from-raw", raw, "--universe", up, "--sponsor-class", "industry", "--out", out])
            self.assertEqual(rc, 0)
            trials = load(out)["trials"]
            self.assertNotIn("NCT00000005", [t["nct_id"] for t in trials])
            self.assertIn("NCT00000008", [t["nct_id"] for t in trials])  # no date, no cut -> kept
            self.assertTrue(all(t["sponsor_class"] == "INDUSTRY" for t in trials))

    def test_max_pages_and_determinism(self):
        with tempfile.TemporaryDirectory() as d:
            raw, up = write_raw(d), make_universe(d)
            o1, o2 = os.path.join(d, "a.json"), os.path.join(d, "b.json")
            run(["--from-raw", raw, "--universe", up, "--max-pages", "1", "--out", o1])
            self.assertEqual(load(o1)["meta"]["total"], 3)
            run(["--from-raw", raw, "--universe", up, "--max-pages", "1", "--out", o2, "--retrieved", "x"])
            t1, t2 = load(o1), load(o2)
            self.assertEqual(t1["trials"], t2["trials"])

    def test_empty_raw_dir_is_error_not_output(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "empty"))
            out = os.path.join(d, "t.json")
            rc, _ = run(["--from-raw", os.path.join(d, "empty"), "--out", out])
            self.assertEqual(rc, 1)
            self.assertFalse(os.path.exists(out))


class FakeResp:
    def __init__(self, obj):
        self.data = json.dumps(obj).encode()

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestNetwork(unittest.TestCase):
    def test_pagination_follows_token_and_saves_raw(self):
        calls = []

        def fake(req, timeout=None):
            calls.append(req.full_url)
            return FakeResp(PAGE1 if "pageToken" not in req.full_url else PAGE2)

        with tempfile.TemporaryDirectory() as d, mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep"):
            out, raw = os.path.join(d, "t.json"), os.path.join(d, "raw")
            rc, _ = run(["--condition", "obesity OR overweight", "--sponsor-class", "INDUSTRY", "--before", "2024-01-05",
                         "--universe", make_universe(d), "--out", out, "--save-raw", raw, "--page-size", "50"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(calls), 2)
            self.assertIn("pageToken=TOKEN2", calls[1])
            self.assertIn("pageSize=50", calls[0])
            self.assertIn("RANGE%5BMIN%2C2024-01-04%5D", calls[0])
            self.assertIn("query.cond=obesity+OR+overweight", calls[0])
            self.assertEqual(sorted(os.listdir(raw)), ["page_0001.json", "page_0002.json"])
            self.assertEqual(load(out)["meta"]["total"], 4)  # INDUSTRY filter drops the university study

    def test_retry_on_429_then_success(self):
        seq = [urllib.error.HTTPError("u", 429, "Too Many", {"Retry-After": "0"}, None), FakeResp({"studies": []})]

        def fake(req, timeout=None):
            r = seq.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        with mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep") as sl:
            page = c.fetch_page({"pageSize": "1"}, retries=3)
        self.assertEqual(page, {"studies": []})
        self.assertTrue(sl.called)

    def test_network_failure_exit_2_and_nothing_written(self):
        def fake(req, timeout=None):
            raise urllib.error.URLError("blocked")

        with tempfile.TemporaryDirectory() as d, mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep"):
            out, agg = os.path.join(d, "t.json"), os.path.join(d, "s.json")
            rc, err = run(["--condition", "obesity", "--out", out, "--aggregate", agg])
            self.assertEqual(rc, 2)
            self.assertIn("--from-raw", err)
            self.assertIn("MCP", err)
            self.assertFalse(os.path.exists(out) or os.path.exists(agg))

    def test_client_error_is_not_retried(self):
        n = []

        def fake(req, timeout=None):
            n.append(1)
            raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b"bad filter"))

        with mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep"):
            with self.assertRaises(c.NetworkError):
                c.fetch_page({}, retries=3)
        self.assertEqual(len(n), 1)


class TestRealSample(unittest.TestCase):
    def test_real_sample_parses(self):
        p = os.path.join(HERE, "fixtures", "ctgov_page_real_sample.json")
        if not os.path.exists(p):
            self.skipTest("real sample not present")
        page = load(p)
        trials, stats = c.collect([page])
        self.assertGreater(len(trials), 0)
        for t in trials:
            self.assertTrue(t["nct_id"].startswith("NCT"))
            self.assertIn(t["phase"], {None, "EARLY_PHASE1", "PHASE1", "PHASE2", "PHASE3", "PHASE4", "NA"})
        self.assertEqual(stats["studies_seen"], len(page["studies"]))


if __name__ == "__main__":
    unittest.main()
