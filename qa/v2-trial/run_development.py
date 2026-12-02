"""Generate blind ballots and independent grades as each acoustic comparison becomes ready."""
import concurrent.futures
import sys
import time
from inventory import ROOT
from receiver import pair,judge


def process(case):
    pair(case)
    judge(case)
    print(case.name,'independent assessment locked',flush=True)


def main():
    names=['opinion','st-22','st-23','st-26','st-27']+[f'archive-{i:02}' for i in range(1,13)]
    remaining=set(names)
    jobs={}
    errors={}
    until=time.monotonic()+900
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        while remaining or jobs:
            for n in names:
                if n not in remaining or len(jobs)>=3:continue
                folder=ROOT/'cases'/n
                if all((folder/v/'hook.json').exists() for v in ('v1','v2')):
                    jobs[pool.submit(process,folder)]=n
                    remaining.remove(n)
            for future,n in list(jobs.items()):
                if future.done():
                    try:future.result()
                    except Exception as e:
                        errors[n]=str(e)
                        print('FAILED',n,repr(e),flush=True)
                    del jobs[future]
            if time.monotonic()>until and remaining:
                raise RuntimeError(f'Missing hook receipts for {sorted(remaining)}')
            if remaining or jobs:time.sleep(.4)
    if errors:raise SystemExit(errors)


if __name__=='__main__':main()
