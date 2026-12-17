# Drain by known key: next(iter(d)) would also time scans of empty slots.
bm_params = {
    (32, 10): (128,),
    (100, 10): (512,),
    (500, 10): (2048,),
    (1000, 10): (4096,),
    (5000, 10): (8192,),
}


def bm_setup(params):
    (size,) = params
    d = {i: i for i in range(size)}
    total = 0

    def run():
        nonlocal total
        for i in range(size):
            total += d.pop(i)

    def result():
        return size, (total, len(d))

    return run, result
