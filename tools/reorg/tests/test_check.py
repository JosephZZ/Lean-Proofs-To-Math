"""Mutation tests for the MOVE checker: each mutation of a correct tree must make it fail.

    python3 tests/test_check.py [generated tree]   (default $RH_HOME/units-compact)
Works on a temporary copy of the .lean files; the generated tree is not modified.
"""
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import check      # noqa: E402
import model      # noqa: E402

TREE = Path(sys.argv[1] if len(sys.argv) > 1 else str(model.RH_HOME / 'units-compact'))
FILE = 'RHUnits/U0_riemannHypothesis/ThisUnitProof.lean'


def mutate_byte(t):
    i = t.index('theorem riemannHypothesis')
    return t[:i] + t[i:].replace(':=', ': =', 1)


def drop_block(t):
    i = t.index('theorem riemannHypothesis')
    j = t.find('\n\n', i) % (len(t) + 1)
    return t[:i] + t[j:]


def duplicate_block(t):
    i = t.index('theorem riemannHypothesis')
    j = t.find('\n\n', i) % (len(t) + 1)
    return t + '\n' + t[i:j] + '\n'


def foreign_line(t):
    return t.replace('\nsection\n', '\nsection\nset_option maxHeartbeats 1\n', 1)


def foreign_open(t):
    return t.replace('\nsection\n', '\nsection\nopen Nat Real\n', 1)


def foreign_comment(t):
    return t + '\n-- a new comment\n'


MUTATIONS = [mutate_byte, drop_block, duplicate_block, foreign_line, foreign_open, foreign_comment]


def main():
    tmp = Path(tempfile.mkdtemp(prefix='reorg_check_test_'))
    try:
        for d in check.NEW_DIRS:
            shutil.copytree(TREE / d, tmp / d)
        ok, _ = check.check(model.SRC, tmp, out=open('/dev/null', 'w'))
        assert ok, 'the unmodified copy must pass'
        print('unmodified copy: PASS')
        original = (tmp / FILE).read_text()
        failures = 0
        for m in MUTATIONS:
            mutated = m(original)
            assert mutated != original, m.__name__
            (tmp / FILE).write_text(mutated)
            ok, res = check.check(model.SRC, tmp, out=open('/dev/null', 'w'))
            print(f'{m.__name__}: {"NOT DETECTED" if ok else "detected"}')
            failures += ok
            (tmp / FILE).write_text(original)
        sys.exit(1 if failures else 0)
    finally:
        shutil.rmtree(tmp)


if __name__ == '__main__':
    main()
