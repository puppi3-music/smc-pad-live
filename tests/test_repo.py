# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Repository checks. Nothing here imports the files it checks.
import ast
import glob
import os
import re
import unittest

from support import REPO

FLOOR = (3, 7)      # Live's embedded Python

SHIPPED = sorted(glob.glob(os.path.join(REPO, 'MVave_SMC_*', '*.py')) +
                 glob.glob(os.path.join(REPO, 'tools', '*.py')))
SUITE = sorted(glob.glob(os.path.join(REPO, 'tests', '*.py')) +
               glob.glob(os.path.join(REPO, 'tests', 'standins', '*.py')) +
               glob.glob(os.path.join(REPO, 'tests', 'standins', '_Framework', '*.py')))

# Strings once corrected in the docs and never to come back: wrong CC numbers,
# a retired port model, old code quoted as a pattern. Add one with every such
# correction.
RETIRED = []

DOC_PATTERNS = ('*.md', 'docs/*', 'spec/*.md', 'presets/*.txt', 'LICENSES/*')

# The spec folder and the project's notes for its tools are kept out of the
# repository, so a comment that cites them leads nowhere for readers.
UNPUBLISHED = re.compile(r'spec/\w+\.md|CLAUDE\.md|'
                         r'\b(?:knobs|pad|stepseq|probe|interface|tests)\.md\b')


def docs():
    found = set()
    for pattern in DOC_PATTERNS:
        for path in glob.glob(os.path.join(REPO, pattern)):
            if os.path.isfile(path):
                found.add(path)
    return sorted(found)


def parses_at_floor(source, name='<source>'):
    ast.parse(source, name, feature_version=FLOOR)


class RepositoryChecks(unittest.TestCase):

    def test_the_floor_check_catches_newer_grammar(self):
        # The check is only worth something if it refuses 3.8+ syntax.
        for newer in ('if (n := 1):\n    pass\n', 'def f(a, /):\n    pass\n'):
            with self.assertRaises(SyntaxError):
                parses_at_floor(newer)

    def test_parses_at_the_floor(self):
        self.assertTrue(SHIPPED)
        for path in SHIPPED + SUITE:
            with open(path, encoding='utf-8') as f:
                source = f.read()
            try:
                parses_at_floor(source, path)
            except SyntaxError as error:
                self.fail('%s does not parse as Python %d.%d: %s'
                          % (os.path.relpath(path, REPO), FLOOR[0], FLOOR[1], error))

    def test_every_python_file_has_its_licence_header(self):
        for path in SHIPPED + SUITE:
            with open(path, encoding='utf-8') as f:
                head = f.read(400)
            self.assertIn('SPDX-License-Identifier: AGPL-3.0-or-later', head,
                          os.path.relpath(path, REPO))

    def test_no_citations_of_unpublished_files(self):
        for path in SHIPPED + SUITE:
            with open(path, encoding='utf-8') as f:
                for number, line in enumerate(f, 1):
                    self.assertIsNone(UNPUBLISHED.search(line), '%s:%d cites an unpublished file'
                                      % (os.path.relpath(path, REPO), number))

    def test_retired_claims_stay_retired(self):
        paths = docs()
        self.assertTrue(paths)
        for claim in RETIRED:
            for path in paths:
                with open(path, encoding='utf-8', errors='replace') as f:
                    self.assertNotIn(claim, f.read(),
                                     '%s: retired claim %r' % (os.path.relpath(path, REPO), claim))


if __name__ == '__main__':
    unittest.main()
