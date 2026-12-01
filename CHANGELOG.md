# Changelog

## 1.0.0

First release.

- `scan`: reads saved JavaScript, HTML and source map files and lists API calls (method, path, parameters, body
  fields), paths with unknown method, WebSocket and event-stream addresses, client-side routes, hosts, GraphQL
  operations and values that look like secrets. Writes HTML, Markdown, JSON and CSV.
- `fetch`: downloads a start page, its scripts, lazy-loaded chunks (webpack, Vite and esbuild styles) and source maps.
- `--authz-matrix`: exports parameter-free GET endpoints as a request list for authz-matrix.
