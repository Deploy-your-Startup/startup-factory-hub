"""CONNECT gateway on the private job network. Resolve and connect to the same public address."""

import asyncio
import ipaddress
import json
import socket
import sys


async def relay(reader, writer):
    while chunk := await reader.read(65536):
        writer.write(chunk)
        await writer.drain()
    writer.close()


async def serve(hosts):
    async def tunnel(reader, writer):
        peer = None
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            method, authority, _ = head.split(b"\r\n", 1)[0].decode("ascii").split()
            host, _, port = authority.partition(":")
            if method != "CONNECT" or port != "443" or host not in hosts:
                writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                await writer.drain()
                return
            addresses = await asyncio.get_running_loop().getaddrinfo(host, 443, family=socket.AF_INET)
            addr = next(ipaddress.ip_address(item[4][0]) for item in addresses)
            if not addr.is_global or addr.is_multicast:
                raise ValueError("Invalid address")
            upstream, peer = await asyncio.wait_for(asyncio.open_connection(str(addr), 443), 10)
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            await asyncio.gather(relay(reader, peer), relay(upstream, writer))
        except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()
            if peer:
                peer.close()

    server = await asyncio.start_server(tunnel, "::", 3128)
    print("ready", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(serve(set(json.loads(sys.argv[1]))))
