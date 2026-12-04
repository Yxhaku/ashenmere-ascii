"""Exercise the Linux guard with a real child and grandchild."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest


@unittest.skipUnless(sys.platform == 'linux', 'Needs Linux process groups')
class LinuxGuard(unittest.TestCase):
    def test_timeout_cleans_up_descendant(self):
        launch = ('from pathlib import Path; import subprocess, sys, time; '
                  'child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"]); '
                  'Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(20)')
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'pid'
            result = subprocess.run(
                [sys.executable, '-m', 'tools.run_capped', '--gib', '1', '--seconds', '2',
                 '--', '-c', launch, str(path)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 124, result.stdout + result.stderr)
            self.assertIn('time limit exceeded', result.stdout)
            stat = Path('/proc') / path.read_text() / 'stat'
            for _ in range(50):
                try:
                    state = stat.read_bytes().rsplit(b')', 1)[1].split()[0]
                except FileNotFoundError:
                    return
                if state == b'Z':
                    return
                time.sleep(.02)
            self.fail(f'Descendant still alive after timeout: {stat}')
