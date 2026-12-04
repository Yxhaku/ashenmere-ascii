"""Drive the media session without a graphical display."""
from time import monotonic, sleep

from ashenmere_ascii.session import Session


def poll_until(session, predicate, timeout=8):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if predicate():
            return
        if not session.closing:
            session.poll()
            session.poll_export()
        sleep(.008)
    raise AssertionError(f'Timed out: {session.status}; {session.export_status}; {session.warning}')


def open_session(test):
    session = Session()

    def close():
        session.close()
        poll_until(session, session.finish_close)

    test.addCleanup(close)
    return session
