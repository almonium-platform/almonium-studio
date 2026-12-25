#!/bin/bash
# usage: runtests.sh <label> ; runs the whole suite in 4 shards from the refactor worktree
WT=${WT:-/home/ok/Code/mine/almonium/almonium-studio-refactor}
V=/home/ok/Code/mine/almonium/almonium-studio/.venv/bin
L=$1; cd $WT; export PYTHONPATH=$WT/src
ls tests/catalog/test_*.py | sort > /tmp/refactor/cat.txt
n=$(wc -l < /tmp/refactor/cat.txt)
split -n l/3 -d /tmp/refactor/cat.txt /tmp/refactor/shard
run(){ name=$1; shift; nice $V/python -m pytest -p no:cacheprovider -q "$@" > /tmp/refactor/$L-$name.log 2>&1; echo "exit $?" >> /tmp/refactor/$L-$name.log; }
run s0 $(cat /tmp/refactor/shard00) &
run s1 $(cat /tmp/refactor/shard01) &
run s2 $(cat /tmp/refactor/shard02) &
run rest $(ls tests/*.py | grep test_) lexicon/tests &
wait
for f in /tmp/refactor/$L-*.log; do echo "== $f"; tail -4 $f; done
