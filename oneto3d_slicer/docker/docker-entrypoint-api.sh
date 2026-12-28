#!/bin/sh
set -e
python -m slicer_service.db.migrate
exec uvicorn slicer_service.main:app --host 0.0.0.0 --port 8000
