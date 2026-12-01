# spa-endpoint-map (`spamap`)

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
- **No dependencies.** Python 3.8 or newer, standard library only. A whole application scans in about a second.

> `spamap fetch` downloads public static files only. Use the results only on systems you are authorised to test.

## Try it

```sh
git clone https://github.com/pxlsecurity/spa-endpoint-map && cd spa-endpoint-map
python3 -m spamap scan examples --print
```

```
## API calls

| Method | Path | Parameters | Body fields | Seen in |
|---|---|---|---|---|
| DELETE | `/api/admin/users/{t}` | t | - | examples/demo-bundle.js |
| GET | `/api/invoices/{t}/pdf?download=1` | t, download | - | examples/demo-bundle.js |
| GET | `/api/orders` | - | - | examples/demo-bundle.js |
| POST | `/api/orders/{t}/refund` | t | - | examples/demo-bundle.js |
| PATCH | `/api/profile/avatar` | - | - | examples/demo-bundle.js |
| POST | `/api/reports/export` | - | - | examples/demo-bundle.js |
| GET | `{base}/me` | - | - | examples/demo-bundle.js |
| PUT | `{base}/users/{t}/roles` | t | roles, notify | examples/demo-bundle.js |
| GET | `{base}/users/{userId}` | userId | - | examples/demo-bundle.js |
| GET | `{base}/users?page={t}` | t, page | - | examples/demo-bundle.js |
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

`fetch` requests the start page, the scripts it loads, lazy-loaded chunks named inside those scripts (webpack, Vite
and esbuild styles) and their source maps. It sends `GET` requests for static files only, to the page's own host
unless you allow others, at five requests per second by default.

**2. Scan.**

```sh
spamap scan files -o out
```

| File | Content |
|---|---|
| `out/endpoints.md` | The report: API calls, paths with unknown method, WebSocket and event streams, GraphQL operations, routes, hosts, values to review |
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
| the same helper with the path alone: `api("/api/profile")` | `GET?`: almost always a GET, but not proven by the code next to it |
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

| Application | Built with | API endpoints found | Method known | Likely GET | Method unknown |
|---|---|---|---|---|---|
| OWASP Juice Shop 17 | Angular | 95 | 90 | 0 | 5 |
| Keycloak 26 admin console | React, Vite | 350 | 326 | 2 | 22 |
| Our reporting product | React, Next.js | 80 | 74 | 1 | 5 |
| Our threat exposure product | React, Next.js | 19 | 16 | 0 | 3 |
| Our scanner product | React, Next.js | 57 | 22 | 10 | 25 |

For Juice Shop, whose API is public, a sample of about 25 user, basket and product endpoints was compared with the
real API and matched; the full list was not compared. The last
row shows the weak spot: when an application stores each path in a variable and makes the request elsewhere, the
path is found but its method is not.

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
- When a path is stored in a variable and the request is made somewhere else, the path is found but the method
  shows as `?`. `GET?` marks a guess: check it before relying on it.
- Names inside `{}` come from the code. In minified code they are often single letters.
- The list of possible secrets is a prompt for review, not a verdict. Many front-end keys are public by design.

## Tests

```sh
python3 -m unittest discover -s tests
```

---

Published by [PXLSec](https://pxlsec.com/) (PXLSecurity LTD., Sofia, Bulgaria): independent penetration testing and
offensive security since 2014. Code is licensed under the [MIT licence](LICENSE). Questions: hello@pxlsec.com.
