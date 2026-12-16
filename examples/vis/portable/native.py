"""Run one trusted entry file over stdin/stdout JSON lines."""

import asyncio
import sys
from adapter import Worker


async def main():
    with open(sys.argv[1]) as entry:
        worker = Worker(entry.read())
    while not worker.stopped:
        line = sys.stdin.readline()
        if not line:
            break
        print(await worker.reply(line))
        sys.stdout.flush()


asyncio.run(main())
