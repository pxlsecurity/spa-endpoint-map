"""Command line: fetch, scan."""

import argparse
import os
import sys

from . import __version__
from .analyze import scan_paths
from .fetch import fetch
from .httpc import Client
from .report import to_authz_matrix, to_csv, to_html, to_json, to_markdown


def say(text=""):
    print(text, file=sys.stderr, flush=True)


def cmd_fetch(args):
    client = Client(rate=args.rate, timeout=args.timeout, proxy=args.proxy, insecure=args.insecure)
    say(f"spamap {__version__}: downloading static files of {args.url} (GET only, {args.rate:g} request(s) per second)")
    saved, skipped = fetch(args.url, args.out, client, args.allow_host or [], args.max_files, not args.no_maps,
                           say if args.verbose else None)
    say(f"{len(saved)} file(s) saved under {args.out}/ with {client.sent} request(s)")
    if skipped:
        say("not downloaded (other hosts; add --allow-host to include): " + ", ".join(skipped[:12]))
    if not saved:
        return 2
    say(f"next: spamap scan {args.out}")
    return 0


def cmd_scan(args):
    for path in args.paths:
        if not os.path.exists(path):
            say(f"error: {path} does not exist")
            return 2
    result = scan_paths(args.paths, use_sourcemaps=not args.no_maps)
    if not result.files and not result.sourcemaps:
        say("error: no JavaScript, HTML or source map files found")
        return 2
    os.makedirs(args.out, exist_ok=True)
    outputs = {"endpoints.html": to_html(result), "endpoints.md": to_markdown(result), "endpoints.json": to_json(result),
               "endpoints.csv": to_csv(result)}
    if args.authz_matrix:
        if not args.base_url:
            say("error: --authz-matrix needs --base-url (the address of the API)")
            return 2
        outputs["authz-requests.json"] = to_authz_matrix(result, args.base_url, args.owner)
    for name, text in outputs.items():
        with open(os.path.join(args.out, name), "w", encoding="utf-8") as handle:
            handle.write(text + ("" if text.endswith("\n") else "\n"))
    apis = [e for e in result.endpoints.values() if e.kind == "api"]
    say(f"{len(result.files)} file(s) read: {len(apis)} API endpoints "
        f"({sum(e.confidence == 'called' for e in apis)} with a known method, "
        f"{sum(e.confidence == 'likely' for e in apis)} with a likely method), {len(result.routes)} routes, "
        f"{len(result.hosts)} hosts, {len(result.graphql)} GraphQL operations, {len(result.secrets)} value(s) to review")
    say(f"reports: {os.path.join(args.out, 'endpoints.html')} (open in a browser); also "
        + ", ".join(n for n in outputs if n != "endpoints.html") + " in the same folder")
    if args.print:
        print(outputs["endpoints.md"])
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="spamap", description="List the API endpoints, routes and hosts hidden in a "
                                     "single-page application's JavaScript bundles. Scanning sends no traffic.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="read saved files and write the endpoint map (no network traffic)")
    p.add_argument("paths", nargs="+", help="folders or files: .js, .html, .map")
    p.add_argument("-o", "--out", default="spamap-out", help="output folder (default: spamap-out)")
    p.add_argument("--no-maps", action="store_true", help="ignore source maps")
    p.add_argument("--print", action="store_true", help="also print the Markdown report")
    p.add_argument("--authz-matrix", action="store_true", help="also write authz-requests.json: the GET endpoints "
                   "without run-time values, as a request list for authz-matrix")
    p.add_argument("--base-url", help="API address used by --authz-matrix, for example https://api.example.com")
    p.add_argument("--owner", default="alice", help="owner identity written by --authz-matrix (default: alice)")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("fetch", help="download a page's scripts, lazy chunks and source maps (GET of static files only)")
    p.add_argument("url", help="address of the application's start page")
    p.add_argument("-o", "--out", default="spamap-files", help="folder for the downloaded files (default: spamap-files)")
    p.add_argument("--allow-host", action="append", help="also download scripts from this host, for example a CDN "
                   "(repeatable). By default only the page's own host is used")
    p.add_argument("--max-files", type=int, default=400)
    p.add_argument("--no-maps", action="store_true", help="do not ask for source maps")
    p.add_argument("--rate", type=float, default=5.0, help="requests per second (default 5)")
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--proxy", help="for example http://127.0.0.1:8080")
    p.add_argument("--insecure", action="store_true", help="do not verify TLS certificates")
    p.add_argument("-v", "--verbose", action="store_true", help="list every file")
    p.set_defaults(func=cmd_fetch)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        say("stopped")
        return 130
