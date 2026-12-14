"""Write the API's OpenAPI schema to docs/openapi.json, or check that it is current.

  python -m iaagp_api.openapi            write docs/openapi.json
  python -m iaagp_api.openapi --check    exit 1 if docs/openapi.json is out of date

The frontend generates its TypeScript types from this file (see docs/API.md),
so it can be built without a running server. Building the schema never opens
or creates a database.
"""
import argparse
import json
import sys

from .main import ROOT, create_app

OUTPUT = ROOT / 'docs' / 'openapi.json'


def render():
    # The path is only recorded; producing the schema doesn't touch it.
    app = create_app(ROOT / 'openapi-export.db')
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description='Export the IAAGP OpenAPI schema.')
    parser.add_argument('--check', action='store_true',
                        help='do not write; exit 1 if the file differs from the code')
    args = parser.parse_args(argv)
    current = render()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding='utf-8') != current:
            print(f'{OUTPUT.relative_to(ROOT)} is out of date. Run: python -m iaagp_api.openapi',
                  file=sys.stderr)
            return 1
        print(f'{OUTPUT.relative_to(ROOT)} is up to date.')
        return 0
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(current, encoding='utf-8', newline='\n')
    print(f'Wrote {OUTPUT.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
