"""The app terminal shell loads ~/.bashrc functions and aliases and prints nothing before the first command."""

import os
import time

from agentkern import proc
from craftwerk.ui_qt.components.terminal import SHELL_INIT, _shell_argv


def _drain(p, seconds):
    out, end = "", time.time() + seconds
    while time.time() < end:
        d = p.read(65536)
        if d:
            out += d if isinstance(d, str) else d.decode(errors="replace")
        time.sleep(0.05)
    return out


def test_a_bashrc_function_runs_and_the_stream_stays_clean(tmp_path):
    (tmp_path / ".bashrc").write_text(
        "[[ $- != *i* ]] && return\n"
        "echo welcome noise\n"
        "PS1='[noisy]$ '\n"
        "zz_fn() { echo zz-ran; }\n"
        "alias zz_al='echo alias-ran'\n"
    )
    env = dict(os.environ, HOME=str(tmp_path), PS1="", PS2="", TERM="dumb", PROMPT_COMMAND="")
    p = proc.ProcSession(_shell_argv(), cwd=str(tmp_path), env=env)
    try:
        p.disable_echo()
        p.write(SHELL_INIT)
        assert _drain(p, 0.8) == ""
        p.write('{ zz_fn\nzz_al\n} ; echo "##CW_DONE:$?##"\n')
        out = _drain(p, 1.0).replace("\r", "")
    finally:
        p.close()
    assert out == "zz-ran\nalias-ran\n##CW_DONE:0##\n", out
