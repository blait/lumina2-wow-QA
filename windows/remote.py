"""Drive the Windows game PC from the Mac. Separate from the Mac platform: nothing here is imported by it, and it changes nothing there.

  uv run python ../windows/remote.py ps "<powershell>"        run as SYSTEM, no screen
  uv run python ../windows/remote.py screen FILE.jpg          what is on the PC's screen now
"""
import base64
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "infra"))
import windows as W  # noqa: E402

DIR = r"C:\qa"


def ps(cmd: str, wait=60) -> str:
    return W.sh(cmd, wait)


def put(path: str, text: str | bytes) -> None:
    b = base64.b64encode(text.encode() if isinstance(text, str) else text).decode()
    parts = [b[i:i + 40000] for i in range(0, len(b), 40000)]  # a command carries about 64 KB; 40000 is a multiple of 4
    for n, x in enumerate(parts):
        r = ps(f"[IO.Directory]::CreateDirectory('{path.rsplit(chr(92), 1)[0]}') | Out-Null; $f=[IO.File]::Open('{path}','{'Create' if n == 0 else 'Append'}'); $d=[Convert]::FromBase64String('{x}'); $f.Write($d,0,$d.Length); $f.Close(); 'written'")
        if "written" not in r:
            raise RuntimeError(r)


def on_screen(cmd: str, name="qa-task") -> str:
    """Run in the logged-in user's session, where the game is. SSM itself has no screen."""
    return ps(f"""$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command "{cmd}"'
$p = New-ScheduledTaskPrincipal -UserId Administrator -LogonType Interactive -RunLevel Highest
Register-ScheduledTask -TaskName {name} -Action $a -Principal $p -Force | Out-Null; Start-ScheduledTask -TaskName {name}""")


LOOK = r"""# one picture, taken the way the official client takes them; sends no input
import sys, time, ctypes; sys.path.insert(0, r'C:\Lumine2\client')
import cv2
from lumine2_client.env.game_env import GeneralGameEnv
g = GeneralGameEnv(crop_to_window=False)
for _ in range(50):
    time.sleep(.1)
    if g.frame_buffer is not None: break
f = g.frame_buffer; h, w = f.shape[:2]; u = ctypes.windll.user32; t = ctypes.create_unicode_buffer(200); u.GetWindowTextW(u.GetForegroundWindow(), t, 200)
cv2.imwrite(r'C:\qa\shot.jpg', cv2.resize(f[:, :, :3], (1280, h * 1280 // w), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 60])
open(r'C:\qa\shot.txt', 'w', encoding='utf8').write(f'{w}x{h} front: {t.value}'); g.close()
"""


def screen(out: str) -> str:
    put(DIR + r"\look.py", LOOK)
    ps(f"Remove-Item {DIR}\\shot.jpg -ErrorAction SilentlyContinue"); on_screen(f"& C:\\Lumine2\\client\\.venv\\Scripts\\python.exe {DIR}\\look.py *> {DIR}\\err.txt"); time.sleep(9)
    n = int(ps(f"(Get-Item {DIR}\\shot.jpg).Length").strip()); data, at = b"", 0
    while at < n:  # a command returns at most 24,000 characters
        data += base64.b64decode(ps(f"$f=[IO.File]::OpenRead('{DIR}\\shot.jpg'); $f.Seek({at},0)|Out-Null; $b=New-Object byte[] 17400; $k=$f.Read($b,0,17400); $f.Close(); [Convert]::ToBase64String($b,0,$k)").strip()); at += 17400
    Path(out).write_bytes(data)
    return ps(f"Get-Content {DIR}\\shot.txt").strip()


if __name__ == "__main__":
    print(ps(sys.argv[2]) if sys.argv[1] == "ps" else screen(sys.argv[2]))
