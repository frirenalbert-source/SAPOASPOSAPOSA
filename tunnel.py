import asyncio
import hashlib
import re
import os
import socket
from ipaddress import ip_address
from aiohttp import ClientSession,ClientTimeout,TCPConnector
from aiohttp.resolver import ThreadedResolver

SOURCE="https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-linux-amd64"
SHA="758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2"


class TunnelResolver(ThreadedResolver):
    """Resolve only this public Quick Tunnel; certificate validation stays enabled."""
    async def resolve(self,host,port=0,family=socket.AF_INET):
        try:
            return await super().resolve(host,port,family)
        except OSError:
            if not re.fullmatch(r"[a-z0-9-]+[.]trycloudflare[.]com",host):
                raise
        async with ClientSession(timeout=ClientTimeout(total=6)) as dns:
            async with dns.get("https://dns.google/resolve",params={"name":host,"type":"A"}) as reply:
                reply.raise_for_status()
                answers=(await reply.json(content_type=None)).get("Answer",[])
        records=[dict(hostname=host,host=a["data"],port=port,family=socket.AF_INET,
                      proto=socket.IPPROTO_TCP,flags=socket.AI_NUMERICHOST)
                 for a in answers if a.get("type")==1 and a["name"].rstrip(".")==host and ip_address(a["data"]).is_global]
        if not records:
            raise OSError("Quick Tunnel DNS pending")
        return records


async def check_public(url,runtime):
    print("Twine Shop: checking",url,flush=True)
    connector=TCPConnector(resolver=TunnelResolver(),ttl_dns_cache=30)
    async with ClientSession(timeout=ClientTimeout(total=20),connector=connector) as client:
        failures=0
        while True:
            try:
                async with client.get(url+"/health",allow_redirects=False) as response:
                    response.raise_for_status()
                    data=await response.json()
                    if data.get("instance")!=runtime["instance"]:
                        raise ValueError("unexpected service")
                if runtime.get("url")!=url:
                    print("Twine Shop: public HTTPS verified",url,flush=True)
                runtime["url"]=url
                failures=0
                await asyncio.sleep(90)
            except Exception as exc:
                failures+=1
                if failures>=2:
                    runtime["url"]=""
                if failures in (1,4,10,20,40):
                    print("Twine HTTPS:",type(exc).__name__,getattr(exc,"status",""),flush=True)
                if failures>=60:
                    raise
                await asyncio.sleep(10)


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
    probe=None
    try:
        while True:
            try:
                line=await asyncio.wait_for(process.stdout.readline(),15)
            except asyncio.TimeoutError:
                if probe and probe.done():
                    await probe
                continue
            if not line:
                break
            if probe and probe.done():
                await probe
            found=re.search(rb"https://[a-z0-9-]+[.]trycloudflare[.]com",line)
            if found and probe is None:
                probe=asyncio.create_task(check_public(found[0].decode(),runtime))
            elif b"Registered tunnel connection" in line:
                print("Twine Shop: tunnel connected",flush=True)
        await process.wait()
    finally:
        if probe:
            probe.cancel()
            await asyncio.gather(probe,return_exceptions=True)
        runtime["url"]=""
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(),6)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
