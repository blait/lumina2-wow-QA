"""Runs on the Windows PC: the official Lumine 2 client, unchanged, with one safety rule: keys that open the chat or the bags are never pressed.

  play.py LOG.jsonl STEPS "instruction"      (5 steps are one second)
Also switches off pointer acceleration, as the client's guide demands, and brings the game to the front.
"""
import ctypes
import sys
import time

sys.path.insert(0, r"C:\Lumine2\client")
NEVER = {"enter", "/", "r",  # open the chat: real people read it
         "b", "delete"}          # the bags: on its second run the model opened them and destroyed an item
u = ctypes.windll.user32


def prepare(title: str) -> None:
    u.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    u.SystemParametersInfoW(4, 0, (ctypes.c_int * 3)(0, 0, 0), 3)  # SPI_SETMOUSE: "enhance pointer precision" off
    u.SystemParametersInfoW(0x71, 0, ctypes.c_void_p(10), 3)       # SPI_SETMOUSESPEED: the default
    now = (ctypes.c_int * 3)(); u.SystemParametersInfoW(3, 0, now, 0); print("mouse acceleration", list(now), flush=True)
    h = u.FindWindowW(None, title)
    u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    print("game in front", bool(u.SetForegroundWindow(h)), flush=True); time.sleep(1)


if __name__ == "__main__":
    log, steps, order = sys.argv[1:4]
    prepare("World of Warcraft")
    import os
    os.chdir(r"C:\Lumine2\client")
    from lumine2_client.env.game_env import GeneralGameEnv
    step = GeneralGameEnv._execute_one_step
    GeneralGameEnv._execute_one_step = lambda self, a: step(self, (a[0], [k for k in a[1] if k.lower() not in NEVER]))
    from lumine2_client.run import main
    main(["--game", "world_of_warcraft_en", "--instruction", order, "--process-name", "Wow.exe", "--start-delay", "1", "--max-steps", steps, "--execution-data-path", log])
