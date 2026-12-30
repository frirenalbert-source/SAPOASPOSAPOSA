import asyncio
import hashlib
import re
import os
from aiohttp import ClientSession,ClientTimeout

SOURCE="https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-linux-amd64"
SHA="758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2"


async def tunnel(root,port,runtime):
    binary=root/"cloudflared"
    if not binary.is_file() or hashlib.sha256(binary.read_bytes()).hexdigest()!=SHA:
        tmp=root/"cloudflared.part"
        digest=hashlib.sha256()
        async with ClientSession(timeout=ClientTimeout(total=150)) as client:
            async with client.get(SOURCE) as r:
                r.raise_for_status()
                with tmp.open("wb") as out:
                    async for chunk in r.content.iter_chunked(131072):
                        digest.update(chunk)
                        out.write(chunk)
        if digest.hexdigest()!=SHA:
            raise ValueError("cloudflared checksum mismatch")
        tmp.chmod(0o700)
        tmp.replace(binary)
    process=await asyncio.create_subprocess_exec(str(binary),"tunnel","--no-autoupdate","--protocol","http2","--url",
        f"http://127.0.0.1:{port}",stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,
        env={k:os.environ[k] for k in ("PATH","HOME","TMPDIR") if k in os.environ})
    try:
        async for line in process.stdout:
            found=re.search(rb"https://[a-z0-9-]+[.]trycloudflare[.]com",line)
            if found:
                runtime["url"]=found[0].decode()
                print("Twine Shop:",runtime["url"],flush=True)
            elif b"Registered tunnel connection" in line:
                print("Twine Shop: tunnel connected",flush=True)
        await process.wait()
    finally:
        runtime["url"]=""
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(),6)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
