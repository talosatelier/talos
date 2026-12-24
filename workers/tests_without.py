"""The tests of workers/pruebas without those of one or more of its folders, as `python -m unittest discover -v` runs them.

    python workers/tests_without.py FOLDER...

It finds them all and takes those out: a folder that nobody names is always run. A file that cannot be imported fails here too, whatever its
folder. It exits with 1 if any test fails, and with 2 if one of those folders is not there or has no tests."""

import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent / "pruebas"


def each(suite):
    for x in suite:
        if isinstance(x, unittest.TestSuite):
            yield from each(x)
        else:
            yield x


def folder(test) -> str:
    return type(test).__module__.partition(".")[0]


def main(out: list) -> int:
    found = list(each(unittest.defaultTestLoader.discover(str(TESTS))))
    wrong = set(out) - {folder(t) for t in found}
    if wrong:
        print(f"no tests in {', '.join(sorted(wrong))}, inside {TESTS}", file=sys.stderr)
        return 2
    kept = unittest.TestSuite(t for t in found if folder(t) not in out)
    return 0 if unittest.TextTestRunner(verbosity=2).run(kept).wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
