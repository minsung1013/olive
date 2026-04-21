import random
import time


def random_delay(min_sec: float = 2, max_sec: float = 5):
    delay = random.uniform(min_sec, max_sec)
    time.sleep(delay)
