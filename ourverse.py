#!/usr/bin/env python3
import sys

# Embedded Windows Python ignores encoding environment variables. Keep agent
# JSON and Chinese startup messages UTF-8 even when output is redirected.
for stream in (sys.stdin,sys.stdout,sys.stderr):
    if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8')

from ourverse.cli import main
if __name__=='__main__':
    raise SystemExit(main())
