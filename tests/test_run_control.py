"""The pause gate: checks block while paused and continue after resume."""

import io
import threading
import time

from src.core.run_control import PAUSE_COMMAND, RunControl, send_command


def test_check_passes_while_running():
    RunControl().check()  # returns instead of blocking


def test_pause_blocks_check_until_resume():
    control = RunControl()
    control.pause()
    passed = threading.Event()

    def worker():
        control.check()
        passed.set()

    threading.Thread(target=worker, daemon=True).start()

    assert not passed.wait(0.2), "check should block while paused"
    control.resume()
    assert passed.wait(2.0), "check should continue after resume"


def test_sleep_does_not_tick_through_a_pause():
    control = RunControl()
    control.pause()
    threading.Timer(0.3, control.resume).start()

    started = time.monotonic()
    control.sleep(0.1)
    elapsed = time.monotonic() - started

    assert elapsed >= 0.3, "paused time should not count as sleep"


def test_toggle_flips_pause_and_resume():
    control = RunControl()
    assert control.toggle() is True
    assert control.paused
    assert control.toggle() is False
    assert not control.paused


def test_listen_reads_commands_from_the_stream():
    control = RunControl()
    thread = control.listen(io.StringIO("pause\n"))
    thread.join(timeout=2)

    assert control.paused


def test_send_command_writes_one_line():
    class FakeProcess:
        stdin = io.StringIO()

        def poll(self):
            return None

    process = FakeProcess()

    assert send_command(process, PAUSE_COMMAND)
    assert process.stdin.getvalue() == "pause\n"


def test_send_command_refuses_a_finished_or_missing_process():
    assert send_command(None, PAUSE_COMMAND) is False

    class Finished:
        stdin = io.StringIO()

        def poll(self):
            return 0

    assert send_command(Finished(), PAUSE_COMMAND) is False
