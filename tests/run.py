# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Runs the whole test suite: no Live, no controller, standard library only.
#
#   python3 tests/run.py            all tests
#   python3 tests/run.py -v         one line per test
#   python3 tests/run.py test_pad   one file (any test_*.py name, without .py)
#
# Exit code 0 when everything passes.
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv):
    verbosity = 2 if '-v' in argv else 1
    names = [a for a in argv if not a.startswith('-')]
    sys.path.insert(0, HERE)
    import support  # noqa: F401  (sets up the import paths)
    loader = unittest.TestLoader()
    if names:
        suite = unittest.TestSuite(loader.loadTestsFromName(n) for n in names)
    else:
        suite = loader.discover(HERE, pattern='test_*.py', top_level_dir=HERE)
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
