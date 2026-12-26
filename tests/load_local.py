"""Small loopback-only smoke load against the development Compose stack."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from urllib.request import build_opener, ProxyHandler


def read(i):
    path = ("/","/archive","/guestbook","/about","/square")[i%5]
    start = perf_counter()
    with build_opener(ProxyHandler({})).open("http://127.0.0.1:18765"+path,timeout=8) as r:
        assert r.status==200 and b"Folio" in r.read()
    return perf_counter()-start


if __name__=="__main__":
    started = perf_counter()
    with ThreadPoolExecutor(8) as pool:
        times = sorted(pool.map(read,range(800)))
    print(len(times),"OK",round(len(times)/(perf_counter()-started),1),"requests/s",
          "p95",round(times[759]*1000,1),"ms")
