#!/usr/bin/env python3
"""Regression tests for install-skills.py."""

import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name('install-skills.py')


class InstallSkillsCliTest(unittest.TestCase):
    def test_help_runs_on_supported_python(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), '--help'],
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('usage:', result.stdout)


if __name__ == '__main__':
    unittest.main()
