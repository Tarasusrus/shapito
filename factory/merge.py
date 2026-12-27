#!/usr/bin/env python3
# Brings the accepted version into the owner's project; refuses if it is not the version that was judged.
import json, subprocess, sys, pathlib, place
R = place.RUNS / sys.argv[1]; mode = sys.argv[2]
if not (R / 'verdict').exists(): sys.exit('nobody has judged this work')
v = json.load(open(R / 'verdict')); h = subprocess.run(['git', '-C', R / 'project', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
if v != {'verdict': 'accept', 'version': h}: sys.exit(f'not accepted: {v}, now {h[:7]}')
if mode == 'gate': print(h[:7]); (R / 'approved-version').write_text(h); sys.exit()
if (R / 'approved-version').read_text() != h: sys.exit('changed after the gate')
subprocess.run(['git', 'clone', '-q', R / 'project', R / 'delivered'], check=True)
