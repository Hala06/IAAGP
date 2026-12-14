"""Start the API on this machine only: python -m iaagp_api [--port 8000]"""
import argparse

import uvicorn

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--port', type=int, default=8000)
parser.add_argument('--reload', action='store_true', help='restart on code changes (development)')
args = parser.parse_args()
# Bound to the loopback address so the API is not reachable from the network.
uvicorn.run('iaagp_api.main:app', host='127.0.0.1', port=args.port, reload=args.reload)
