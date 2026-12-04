import time


def retry(fn, attempts=3, delay=0.5):
    for attempt in range(attempts):
        try:
            return fn()
        except:
            if attempt == attempts - 1:
                raise
            time.sleep(delay * (2**attempt))


def first_non_empty(values):
    for value in values:
        if value != None and value != "":
            return value
    return None
