"""H1Panel entry point. Steam Idler and Twine are independent processes."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent
node = root / ".node22/runtime/bin/node"
steam = root / "steam-idler-main"
shop = root / "twine"
env = {k:v for k,v in os.environ.items() if not k.startswith(("TWINE_", "BOT_TOKEN", "FOXRELOAD"))}
env["PATH"] = str(node.parent) + os.pathsep + env.get("PATH","")
services = {
    "Twine Shop": ([sys.executable, "-u", "app.py"], shop, os.environ.copy()),
}
# A standalone installation can keep app.py in the same directory as this
# launcher. H1Panel installations may also include the optional Steam service.
if not (shop / "app.py").is_file() and (root / "app.py").is_file():
    services["Twine Shop"] = ([sys.executable, "-u", "app.py"], root, os.environ.copy())
if node.is_file() and (steam / "idler.js").is_file():
    services["Steam Idler"] = ([str(node), "idler.js"], steam, env)
children = {}
retry = {}
stopping = False

def stop(*args):
    global stopping
    stopping = True

def start():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        while not stopping:
            for name,(cmd,folder,environment) in services.items():
                child = children.get(name)
                if child and child.poll() is None:
                    continue
                if child:
                    print(name, "exited", child.returncode, flush=True)
                    del children[name]
                    retry[name] = time.monotonic()+15
                if time.monotonic() < retry.get(name,0):
                    continue
                try:
                    children[name] = subprocess.Popen(cmd,cwd=folder,env=environment)
                    print(name,"started",children[name].pid,flush=True)
                except OSError as exc:
                    print(name, "launch failed", exc, flush=True)
                    retry[name] = time.monotonic()+30
            time.sleep(1)
    finally:
        for proc in children.values():
            if proc.poll() is None:
                proc.terminate()
        for proc in children.values():
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

if __name__ == "__main__":
    start()
