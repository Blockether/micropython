// requires: vis-profile
const mp = await (await import(process.argv[2])).loadMicroPython();

await mp.runPythonAsync(`
import asyncio

marker = 'parent'

def work(data, *, scale):
    global marker
    marker = 'worker'
    data.append(sum(range(10000)) * scale)
    return marker, data

def fail():
    raise ValueError('bad input')

def spin():
    while True:
        pass

value = [b'abc', {2: (True, None)}]
result = await asyncio.to_thread(work, value, scale=2)
assert result == ('worker', value + [99990000])
assert marker == 'parent' and len(value) == 2
print('isolated')
try:
    await asyncio.to_thread(fail)
except ValueError as exc:
    print(exc.args[0])
def closure(x):
    return lambda: x

for f, args in [(print, ()), (lambda x: x, (object(),)), (lambda: object(), ()),
                (closure(5), ()), (lambda x=1: x, ())]:
    try:
        await asyncio.to_thread(f, *args)
    except TypeError:
        print('unsupported')

task = asyncio.create_task(asyncio.to_thread(spin))
await asyncio.sleep_ms(100)
task.cancel()
try:
    await task
except asyncio.CancelledError:
    print('cancelled')
print(await asyncio.gather(asyncio.to_thread(lambda: 42), asyncio.to_thread(lambda: 7)))
`);
