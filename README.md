# spa-endpoint-map (`spamap`)

[![tests](https://github.com/pxlsecurity/spa-endpoint-map/actions/workflows/tests.yml/badge.svg)](https://github.com/pxlsecurity/spa-endpoint-map/actions/workflows/tests.yml)

List the API endpoints hidden in a single-page application's JavaScript, without sending a request to the API.

A modern web application ships its whole client to the browser: every API call any role can make is somewhere in the
JavaScript bundles, including calls behind screens your test account cannot open. `spamap` reads the saved bundles
and writes the map: method, path, parameters, request body fields, client-side routes, hosts, GraphQL operations and
values that look like secrets.

- **Scanning is offline.** `spamap scan` reads files from disk and sends nothing.
- **Understands minified code.** Paths split across concatenations, template literals and `.concat()` calls are put
  back together: `"/api/users/"+e.id+"/roles"` becomes `/api/users/{id}/roles`.
- **Uses source maps when they exist.** Original source files inside `.map` files are unpacked and read as well.
- **Follows the application's own conventions.** Service classes with a base address, request helper functions
  that take the method as an option or argument, download links and client-side navigation are recognised.
- **Reads minified code correctly.** Regular expressions, template literals and comments are recognised, so a quote
  inside a regular expression does not hide the rest of the file.
- **No dependencies.** Python 3.8 or newer, standard library only.

![The endpoint map of OWASP Juice Shop: method, path, parameters and body fields for each API call](docs/report.png)

> `spamap fetch` downloads public static files only. Use the results only on systems you are authorised to test.

## Try it

```sh
git clone https://github.com/pxlsecurity/spa-endpoint-map && cd spa-endpoint-map
python3 -m spamap scan examples --print      # also writes spamap-out/endpoints.html
```

```
## API calls

| Method | Path | Parameters | Body fields | Seen in |
| DELETE | `/api/admin/users/{t}` | t | - | demo-bundle.js |
| GET | `/api/invoices/{t}/pdf?download=1` | t, download | - | demo-bundle.js |
| GET | `/api/orders` | - | - | demo-bundle.js |
| POST | `/api/orders/{t}/refund` | t | - | demo-bundle.js |
| PATCH | `/api/profile/avatar` | - | - | demo-bundle.js |
| POST | `/api/reports/export` | - | - | demo-bundle.js |
| GET | `{base}/me` | - | - | demo-bundle.js |
| PUT | `{base}/users/{t}/roles` | t | roles, notify | demo-bundle.js |
| GET | `{base}/users/{userId}` | userId | - | demo-bundle.js |
| GET | `{base}/users?page={t}` | t, page | - | demo-bundle.js |
```

`{name}` marks a value filled in at run time (minified code often leaves one-letter names). `{base}` is the API base
address held in a variable.

## Install

```sh
pip install git+https://github.com/pxlsecurity/spa-endpoint-map     # gives the `spamap` command
# or run from a clone without installing:
python3 -m spamap --help
```

## Use

**1. Get the files.** Either save them yourself (browser developer tools, or your proxy), or let the tool download
them:

```sh
spamap fetch https://app.example.com/ -o files
spamap fetch https://app.example.com/ -o files --allow-host cdn.example.com   # scripts served from another host
```

`fetch` requests the start page, the scripts it loads, lazy-loaded chunks and their source maps. For webpack it
works out the chunk file names from the loader's naming function and the chunk numbers used across all scripts; for
Vite and esbuild it follows the `import("./chunk.js")` references. Checked against one running application of each kind: every script was found for the Angular and Vite builds;
for Next.js the lazy-loaded chunks were found and the endpoint list matched a scan of the full build. It sends `GET` requests for static files only, to the page's own host
unless you allow others, at five requests per second by default.

**2. Scan.**

```sh
spamap scan files -o out
```

| File | Content |
|---|---|
| `out/endpoints.html` | The report for reading: counters, a filter box, API calls, paths with unknown method, WebSocket and event streams, values to review, GraphQL operations, hosts, routes |
| `out/endpoints.md` | The same content as Markdown, for pasting into notes or a report |
| `out/endpoints.json` | The same, for scripts |
| `out/endpoints.csv` | One line per endpoint, for a spreadsheet |

**3. Use the map.** Typical next steps in a penetration test:

- Compare the list with what your accounts can reach through the interface. Calls that exist in the code but not in
  your menu (`/api/admin/...`, `/internal/...`) are the first candidates for access control testing.
- Check each host: forgotten staging and internal API addresses often remain in production bundles.
- Review each value flagged as a possible secret. Values are shown shortened.

## What it recognises

| In the code | In the report |
|---|---|
| `http.get(...)`, `.post(...)`, `.put(...)`, `.patch(...)`, `.delete(...)` (Angular, axios and similar clients) | method and path; for `POST`, `PUT`, `PATCH` the field names of an object passed as the body |
| `fetch(url, {method: ...})`, `axios({url, method})`, `$.ajax({url, type})` | method and path |
| `xhr.open("PATCH", url)` | method and path |
| the application's own helper: `api("/team/users", {method: "POST"})` or `api("/switch", "POST", body)` | method and path; `POST/PUT` when the code chooses between two |
| the same helper with the path alone or with a condition: `api("/api/profile")`, `useData("/api/items", enabled)` | `GET?`: an informed guess |
| the same helper with a data object: `api("/api/import", {ids})` | `POST?`: an informed guess |
| the key of a data-fetching hook: `queryKey: ["/api/me/settings"]` | `GET?` |
| a path kept in a variable: `const u = "/api/orders/" + id; ... fetch(u, {method: "POST"})` | the method from the place where the variable is used |
| a service class: `this.host = base + "/api/Cards"`, then `this.http.get(this.host + "/" + id)` | the completed path `{base}/api/Cards/{id}` with its method |
| `const K = "/api/research"` used later as `K + "/" + id` | the completed path `/api/research/{id}` |
| `href`, `src`, `window.open(...)`, `location.replace(...)` pointing at an API path | `GET` (a download or redirect) |
| `new WebSocket(url)`, `new EventSource(url)` | `WS` and `SSE` entries |
| a string that looks like an API path, with no call next to it | "API paths with unknown method" |
| `{path: "/orders/:id", component: ...}`, `routerLink`, `router.navigate(...)`, `router.push(...)` | client-side routes |
| `query Name(...)`, `mutation Name(...)` | GraphQL operations |
| cloud keys, tokens, private keys, and values assigned to names such as `clientSecret` or `apiKey` | values to review |

In HTML files only the code inside `<script>` blocks is read, so page links and structured data are not reported.
Addresses of other services that are only stored, never called (for example lists inside third-party libraries),
appear under Hosts and not as endpoints. Paths used only in comparisons or as placeholder text are ignored.

## How well it does on real applications

Measured on production builds of five applications:

| Application | Built with | API endpoints found | Method known | Method likely (`GET?`, `POST?`) | Method unknown |
|---|---|---|---|---|---|
| OWASP Juice Shop 17 | Angular | 97 | 92 | 0 | 5 |
| Keycloak 26 admin console | React, Vite | 353 | 326 | 3 | 24 |
| Our reporting product | React, Next.js | 81 | 75 | 1 | 5 |
| Our threat exposure product | React, Next.js | 53 | 47 | 2 | 4 |
| Our scanner product | React, Next.js | 73 | 29 | 34 | 10 |

For Juice Shop, whose API is public, a sample of about 25 user, basket and product endpoints was compared with the
real API and matched; the full list was not compared. The last row shows the weak spot: an application that sends
every request through its own data-fetching hooks. The paths are found, but for many of them the method is an
informed guess and not read from the code.

## Feed authz-matrix

`spamap` can write the parameter-free `GET` endpoints as a request list for
[authz-matrix](https://github.com/pxlsecurity/authz-matrix), which replays them as several users and shows who
receives data they should not:

```sh
spamap scan files -o out --authz-matrix --base-url https://api.example.com --owner alice
# -> out/authz-requests.json
```

## Limits

- It reads text; it does not run the code. A URL built in several steps far apart, or fetched from a configuration
  endpoint at run time, will be missed or reported with an unknown method.
- A method ending in `?` is a guess from how the path is used. How often it is right has not been measured: confirm it.
- A path used far from where it is built (more than a screen of code away, or in another file) keeps the method `?`.
- Names inside `{}` come from the code. In minified code they are often single letters.
- The list of possible secrets is a prompt for review, not a verdict. Many front-end keys are public by design.

## Tests

```sh
python3 -m unittest discover -s tests
```

---

Published by [PXLSec](https://pxlsec.com/) (PXLSecurity LTD., Sofia, Bulgaria): independent penetration testing and
offensive security since 2014. Code is licensed under the [MIT licence](LICENSE). Questions: hello@pxlsec.com.
