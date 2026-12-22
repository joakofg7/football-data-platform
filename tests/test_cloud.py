"""Cloud protocol tests: synthetic fixtures and mocked Azure REST requests."""
import io
from contextlib import redirect_stdout, redirect_stderr
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from fdp import cloud, platform
from test_incremental import fixture_config, make_snapshot


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = cloud.DirectoryStore(self.root/"store")
        c1, c2 = fixture_config(), fixture_config(cid=55, sid=282)
        self.sources = [(c1, make_snapshot(self.root/"raw1", c1, [1])),
                        (c2, make_snapshot(self.root/"raw2", c2, [2]))]

    def tearDown(self):
        self.temp.cleanup()

    def refresh(self):
        return cloud.refresh(self.store, self.sources, offline=True)

    def pointer(self):
        return cloud.read_current(self.store, self.root)[0]

    def test_initial_publish_restore_verify_and_noop(self):
        a = self.refresh()
        self.assertEqual(a["checkpoint"]["quality"]["matches"], 2)
        b = self.refresh()
        self.assertEqual(b["checkpoint"]["previous_generation"], a["checkpoint"]["generation"])
        self.assertTrue(all(x["counts"]["unchanged"] == 1 for x in b["partitions"]))
        r = cloud.restore(self.store, b["checkpoint"], self.root/"restore", verify_bi=True)
        self.assertEqual(r["current_quality"]["summary"]["matches"], 2)
        self.assertEqual(len([x for x in r["runs"] if x["status"]=="SUCCEEDED"]), 4)
        history = cloud.read_generation(self.store, self.root, a["checkpoint"]["generation"])
        self.assertEqual(history, a["checkpoint"])
        cloud.restore(self.store, history, self.root/"history", verify_bi=True)

    def test_quality_failure_on_second_partition_keeps_previous_generation(self):
        a = self.refresh()
        c, raw = self.sources[1]
        make_snapshot(raw, c, [2], bad_score=True)
        with self.assertRaises(platform.QualityFailure):
            self.refresh()
        self.assertEqual(self.pointer(), a["checkpoint"])

    def test_missing_source_preserves_committed_checkpoint(self):
        a = self.refresh()
        (self.sources[1][1]/"manifest.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.refresh()
        self.assertEqual(self.pointer(), a["checkpoint"])

    def test_corrupted_state_fails_closed(self):
        m = self.refresh()["checkpoint"]
        p = self.store.root/cloud.STATE/cloud.prefix(m["generation"])/cloud.STATE_FILES[0]
        p.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            self.refresh()
        self.assertEqual(self.pointer(), m)

    def test_corrupted_bi_detected(self):
        m = self.refresh()["checkpoint"]
        p = self.store.root/cloud.BI/cloud.prefix(m["generation"])/"fact_team_match.csv"
        p.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            cloud.restore(self.store,m,self.root/"restore",verify_bi=True)

    def test_upload_failure_never_commits_pointer(self):
        a = self.refresh()["checkpoint"]
        put = self.store.put
        def fail(container, name, source, expected=None):
            if name.endswith("fact_team_match.csv"):
                raise cloud.StorageError("simulated failure")
            return put(container, name, source, expected)
        with patch.object(self.store,"put",side_effect=fail):
            with self.assertRaises(cloud.StorageError):
                self.refresh()
        self.assertEqual(self.pointer(), a)

    def test_competing_writer_compare_and_swap(self):
        a = self.refresh()["checkpoint"]
        put = self.store.put
        winner = {}
        def race(container, name, source, expected=None):
            if name == cloud.POINTER:
                # A second refresh sees the same old pointer, then commits first.
                with patch.object(self.store,"put",side_effect=put):
                    winner.update(self.refresh()["checkpoint"])
                return put(container,name,source,expected)
            return put(container,name,source,expected)
        with patch.object(self.store,"put",side_effect=race):
            with self.assertRaises(cloud.Conflict):
                self.refresh()
        self.assertEqual(self.pointer(),winner)
        self.assertEqual(winner["previous_generation"],a["generation"])

    def test_ambiguous_commit_reconciles(self):
        put = self.store.put
        def lost_reply(container,name,source,expected=None):
            r = put(container,name,source,expected)
            if name == cloud.POINTER:
                raise cloud.StorageError("reply lost")
            return r
        with patch.object(self.store,"put",side_effect=lost_reply):
            a = self.refresh()
        self.assertEqual(self.pointer(), a["checkpoint"])

    def test_pointer_rejects_unexpected_files_and_bad_generation(self):
        m = self.refresh()["checkpoint"]
        m["state"][0]["file"] = "../warehouse.sqlite"
        with self.assertRaises(ValueError):
            cloud.manifest_valid(m)
        m["generation"] = "../../credential"
        with self.assertRaises(ValueError):
            cloud.manifest_valid(m)

    def test_cli_keeps_json_stdout_separate_from_progress(self):
        def fake_refresh(*args, **kwargs):
            print("Acquired/verified files")
            return {"status":"PUBLISHED"}
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("sys.argv", ["cloud", "refresh", "--local-store", str(self.store.root)]), \
                patch.object(cloud, "refresh", side_effect=fake_refresh), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            cloud.main()
        self.assertEqual(json.loads(stdout.getvalue()), {"status":"PUBLISHED"})
        self.assertIn("Acquired/verified files", stderr.getvalue())

    def test_bi_allowlist_excludes_event_detail_and_database(self):
        a = self.refresh()["checkpoint"]
        self.assertEqual({x["file"] for x in a["bi"]},set(cloud.BI_FILES))
        self.assertNotIn("fact_event.csv", cloud.BI_FILES)
        self.assertTrue(all(x["file"].endswith((".csv",".json")) for x in a["bi"]))


class MockResponse(io.BytesIO):
    def __init__(self,body=b"",etag='"etag"'):
        super().__init__(body)
        self.headers={"ETag":etag,"Content-Length":str(len(body))}


class MockOpener:
    def __init__(self, response=None, error=None):
        self.response,self.error=response,error
        self.requests=[]
    def open(self, req, timeout):
        self.requests.append((req, req.data.read() if req.data else None))
        if self.error: raise self.error
        return self.response


class AzureContractTests(unittest.TestCase):
    def test_put_uses_bearer_md5_and_compare_and_swap(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.json";p.write_bytes(b"{}")
            for expected,header,value in ((None,"If-none-match","*"),('"old"',"If-match",'"old"')):
                opener=MockOpener(MockResponse())
                store=cloud.AzureStore("fdptest",token="fake-token",opener=opener)
                self.assertEqual(store.put(cloud.BI,"current.json",p,expected),'"etag"')
                req,body=opener.requests[0]
                self.assertEqual(req.full_url,"https://fdptest.blob.core.windows.net/fdp-bi/current.json")
                self.assertEqual(req.method,"PUT")
                self.assertEqual(req.get_header(header),value)
                self.assertEqual(req.get_header("Authorization"),"Bearer fake-token")
                self.assertEqual(req.get_header("Content-length"),"2")
                self.assertEqual(req.get_header("Content-md5"),"mZFLkyvTelC5g8XnyQrpOw==")
                self.assertEqual(body,b"{}")

    def test_get_returns_etag_for_same_response_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"out"
            opener=MockOpener(MockResponse(b"data",'"revision"'))
            store=cloud.AzureStore("fdptest",token="fake-token",opener=opener)
            self.assertEqual(store.get(cloud.BI,"current.json",p),'"revision"')
            self.assertEqual(p.read_bytes(),b"data")

    def test_error_mapping_404_blob_vs_container_and_412(self):
        for status,code,error in [(404,"BlobNotFound",cloud.Missing),
            (404,"ContainerNotFound",cloud.StorageError),(412,"ConditionNotMet",cloud.Conflict),
            (403,"AuthorizationPermissionMismatch",cloud.StorageError)]:
            e=HTTPError("https://example.test",status,"failed",{"x-ms-error-code":code},None)
            store=cloud.AzureStore("fdptest",token="fake-token",opener=MockOpener(error=e))
            with self.assertRaises(error):
                store.request("GET",cloud.BI,"current.json")

    def test_transport_error_does_not_expose_token(self):
        store=cloud.AzureStore("fdptest",token="fake-secret",opener=MockOpener(error=URLError("fake-secret")))
        with self.assertRaises(cloud.StorageError) as ctx:
            store.request("GET",cloud.BI,"current.json")
        self.assertNotIn("fake-secret",str(ctx.exception))

    def test_key_and_account_validation(self):
        with self.assertRaises(ValueError):
            cloud.AzureStore("bad.example",token="fake")
        with self.assertRaises(ValueError):
            cloud.key(cloud.BI,"../private")
