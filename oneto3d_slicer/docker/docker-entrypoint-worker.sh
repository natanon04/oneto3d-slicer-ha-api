#!/bin/sh
set -e
python3 -m slicer_service.db.migrate
exec python3 workers/rq_worker.py
