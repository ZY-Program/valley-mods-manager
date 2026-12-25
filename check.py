"""Run all backend tests once and require both dependency-risk groups."""

import sys
import unittest
from pathlib import Path


class CheckResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.missing = {
            "test_dependency_risk.DependencyRiskTests",  # G1
            "test_dependency_risk.RiskPolicyTests",  # G2
        }

    def startTest(self, test):
        super().startTest(test)
        self.missing.discard(f"{type(test).__module__}.{type(test).__qualname__}")

    def wasSuccessful(self):
        return super().wasSuccessful() and not (self.missing or self.skipped or self.expectedFailures)


def main() -> int:
    tests = Path(__file__).resolve().parent / "tests"
    suite = unittest.defaultTestLoader.discover(str(tests))
    result = unittest.TextTestRunner(verbosity=2, resultclass=CheckResult).run(suite)
    if result.missing:
        print("G3: no tests ran for", ", ".join(sorted(result.missing)), file=sys.stderr)
    if result.skipped or result.expectedFailures:
        print("G3: skipped tests and expected failures are not allowed", file=sys.stderr)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
