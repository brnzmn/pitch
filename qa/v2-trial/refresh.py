"""Refresh source joins, materialize verified ballots, and export the speaker packets."""
from survey import update
from publish import main
from inventory import ROOT
import fcntl

if __name__=='__main__':
    with (ROOT/'refresh.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        update()
        main()
