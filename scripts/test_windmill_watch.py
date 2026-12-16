import os
import unittest
from unittest.mock import patch

import windmill_watch as watch


class WatchTests(unittest.TestCase):
    def test_release(self):
        watch.version(watch.pinned())
        self.assertEqual(list(watch.notices("v1.10.0", "v1.9.9", [])), [])
        self.assertEqual(list(watch.notices("v1.10.0", "v1.10.0", [])), [])
        key, _, body = next(watch.notices("v1.9.9", "v1.10.0", []))
        self.assertEqual(key, "v1.10.0")
        self.assertIn("compare/v1.9.9...v1.10.0", body)
        self.assertIn("releases/tag/v1.10.0", body)
        with self.assertRaises(ValueError):
            list(watch.notices("v1.9.9", "v1.10.0-rc1", []))

    def test_security_even_without_release(self):
        advisory = {
            "ghsa_id": "GHSA-test",
            "severity": "high",
            "vulnerabilities": [{"vulnerable_version_range": ">= 1.0.0, < 1.2.0"}],
        }

        def check(tag):
            return list(watch.notices(tag, tag, [advisory]))

        self.assertIn("[Security]", check("v1.1.9")[0][1])
        self.assertFalse(check("v1.2.0"))
        self.assertFalse(check("v0.9.9"))
        advisory["vulnerabilities"] = []
        self.assertTrue(check("v1.2.0"))
        advisory["withdrawn_at"] = "2026-01-01"
        self.assertFalse(check("v1.2.0"))

    @patch.dict(os.environ, GITHUB_REPOSITORY="example/hub")
    @patch.object(watch, "api")
    def test_publish_once_even_if_closed(self, api):
        latest = {"tag_name": "v99.0.0"}
        api.side_effect = [latest, [], [], {"html_url": "issue"}]
        watch.main(True)
        endpoint, payload = api.call_args.args
        self.assertEqual(endpoint, "repos/example/hub/issues")
        api.side_effect = [latest, [], [dict(payload, user={"login": "github-actions[bot]"})]]
        watch.main(True)
        self.assertIn("state=all&per_page=100", api.call_args.args[0])
