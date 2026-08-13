import unittest
from unittest import mock

from api import health_payload


class HealthVersionTest(unittest.TestCase):
    def test_returns_public_build_metadata(self):
        with mock.patch("api.cfg.APP_VERSION", "0.1.0"), \
             mock.patch("api.cfg.GIT_COMMIT", "abc123def456"), \
             mock.patch("api.cfg.BUILD_TIME", "2026-08-13T08:00:00Z"), \
             mock.patch("api.cfg.DRY_RUN", False):
            self.assertEqual(health_payload(), {
                "ok": True,
                "service": "aihr-table",
                "dry_run": False,
                "version": "0.1.0",
                "git_commit": "abc123def456",
                "build_time": "2026-08-13T08:00:00Z",
            })


if __name__ == "__main__":
    unittest.main()
