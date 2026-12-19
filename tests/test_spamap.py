import json
import os
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from spamap import cli  # noqa: E402
from spamap.analyze import Result, scan_paths, scan_text  # noqa: E402
from spamap.fetch import webpack_chunks  # noqa: E402
from spamap.jslex import joined, placeholder  # noqa: E402


def endpoints(js):
    result = Result()
    scan_text(js, "t.js", result)
    return {(e.method, e.path): e for e in result.endpoints.values()}, result


class Lexer(unittest.TestCase):
    def values(self, js):
        return [l.value for l in joined(js)]

    def test_concatenation_templates_and_concat_calls(self):
        self.assertEqual(self.values('a="/api/users/"+e.id+"/roles"'), ["/api/users/{id}/roles"])
        self.assertEqual(self.values("f(`/api/o/${t.orderId}/items?page=${p+1}`)"), ["/api/o/{orderId}/items?page={p}"])
        self.assertEqual(self.values('"/api/files/".concat(e,"/download")'), ["/api/files/{e}/download"])
        self.assertEqual(self.values('x(this.baseUrl+"/inv/"+encodeURIComponent(n))'), ["{baseUrl}/inv/{n}"])
        self.assertEqual(self.values("z='/api/search?q='+q;"), ["/api/search?q={q}"])

    def test_comments_escapes_and_stray_quotes(self):
        self.assertEqual(self.values('// "no"\n/* "no" */ a="y\\u0041\\x42\\"";'), ['yAB"'])
        self.assertEqual(self.values("var re=/it's/;\nw=\"ok\";"), ["ok"])
        self.assertEqual(self.values('u="https://h.example/a"; // tail'), ["https://h.example/a"])

    def test_regular_expressions_do_not_break_string_reading(self):
        js = 'a=x.replace(/"/g,"&quot;").split(/[\'"]/);b=c/2/d;e=f?/it"s/.test(g):"/api/after-regex";h=i/j;k="/api/last"'
        self.assertEqual(self.values(js), ["&quot;", "/api/after-regex", "/api/last"])
        self.assertEqual(self.values('r=/[/"]+/i;u=`/api/${a/b}/x`;return/"/.test(v)?"/api/y":"n"'),
                         ["/api/{b}/x", "/api/y", "n"])

    def test_placeholder_names(self):
        self.assertEqual(placeholder("this.apiBase"), "{apiBase}")
        self.assertEqual(placeholder("encodeURIComponent(e.id)"), "{id}")
        self.assertEqual(placeholder("t"), "{t}")


class Analysis(unittest.TestCase):
    def test_methods_from_clients_fetch_xhr_and_axios(self):
        found, _ = endpoints('''
            s.http.post("/api/items",{name:n,price:p,meta:{deep:1}});  s.http.delete(`/api/items/${id}`);
            fetch("/api/a"); fetch("/api/b",{method:"PUT",body:x}); axios({method:"patch",url:"/api/c"});
            r.open("DELETE","/api/d"); $http.get(base+"/api/e");
        ''')
        self.assertEqual(sorted(k for k in found), [("DELETE", "/api/d"), ("DELETE", "/api/items/{id}"),
                         ("GET", "/api/a"), ("GET", "{base}/api/e"), ("PATCH", "/api/c"), ("POST", "/api/items"),
                         ("PUT", "/api/b")])
        self.assertEqual(found[("POST", "/api/items")].body_keys, ["name", "price", "meta"])

    def test_method_of_a_neighbour_call_is_not_borrowed(self):
        found, _ = endpoints('fetch("/api/x",{method:"POST"});const i=t=>fetch(`/api/y/${t}`)')
        self.assertIn(("GET", "/api/y/{t}"), found)

    def test_noise_is_left_out(self):
        found, result = endpoints('a="application/json";b="http://www.w3.org/2000/svg";c="/static/logo.svg";'
                                  'd="/";e="M10 10/20";f="/a";g="text/html"')
        self.assertEqual((found, result.hosts), ({}, {}))

    def test_structured_data_and_page_links_are_not_calls(self):
        found, _ = endpoints('x={"@type":"Service","url":"https://shop.example/api/thing"};')
        self.assertEqual([k for k in found if k[0] != "?"], [])
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "i.html"), "w") as handle:
            handle.write('<a href="/api/linked">x</a><script type="application/ld+json">{"url":"/api/ld"}</script>'
                         '<script>fetch("/api/real")</script>')
        self.assertEqual({(e.method, e.path) for e in scan_paths([folder]).endpoints.values()}, {("GET", "/api/real")})

    def test_application_request_helpers(self):
        found, result = endpoints('''
            await e("/team/users/"+id+"/activation",{method:"POST",body:JSON.stringify({v:1})});
            n(await s("/team/users"+(u?"/"+u.id:""),{method:u?"PUT":"POST",body:b}));
            await n("/api/auth/shared/switch","POST",{workspace_id:w});
            const d=await (0,r.d)("/api/auth/shared/roles"); cache.add("/api/scans/"+e); if("/api/login"!==p){}
            x.startsWith("/api/admin"); router.push("/settings/team"); a={href:"/api/reports/"+id+"/pdf"}; b={href:"/pricing"};
        ''')
        self.assertEqual(sorted(found), [("?", "/api/scans/{e}"), ("GET", "/api/reports/{id}/pdf"),
                                         ("GET?", "/api/auth/shared/roles"),
                                         ("POST", "/api/auth/shared/switch"), ("POST", "/team/users/{id}/activation"),
                                         ("POST/PUT", "/team/users")])
        self.assertEqual(sorted(result.routes), ["/pricing", "/settings/team"])

    def test_helpers_with_extra_arguments_and_query_keys(self):
        found, _ = endpoints('''
            h=lC("/api/domains","domains"===e); await sz("/api/me/llm-model",{llm_model_key:n||null},"PUT");
            t=await sz("/api/reports/import",{finding_ids:h}); await lS("/api/scans/"+v+"/start",{},"POST",id);
            r=useQuery({queryKey:["/api/me/settings"],queryFn:()=>z()}); label(t("/api/not-a-request",1));
        ''')
        self.assertEqual(sorted(found), [("?", "/api/not-a-request"), ("GET?", "/api/domains"), ("GET?", "/api/me/settings"),
                                         ("POST", "/api/scans/{v}/start"), ("POST?", "/api/reports/import"),
                                         ("PUT", "/api/me/llm-model")])

    def test_path_kept_in_a_variable(self):
        found, _ = endpoints('''
            function a(id){const u="/api/orders/"+id+"/refund";log("refund");return fetch(u,{method:"POST",body:b})}
            function b(d){let m="/api/scans?limit=25&offset="+25*d,g=useQuery({queryKey:[m],queryFn:()=>q(m)});return g}
            function c(){var w="/api/export/all";w="/api/other";return 1}
        ''')
        self.assertEqual(found[("POST", "/api/orders/{id}/refund")].confidence, "called")
        self.assertIn(("GET?", "/api/scans?limit=25&offset={d}"), found)
        self.assertIn(("?", "/api/export/all"), found)

    def test_service_base_address_in_a_class(self):
        found, _ = endpoints('''
            class A{constructor(e){this.http=e,this.hostServer=O.hostServer,this.host=this.hostServer+"/api/Cards"}
              get(){return this.http.get(this.host)} one(e){return this.http.get(`${this.host}/${e}`)}
              save(e){return this.http.post(this.host+"/",e)}}
            class B{constructor(e){this.http=e,this.host=this.hostServer+"/rest/basket"}
              find(e){return this.http.get(`${this.host}/${e}`)} pay(e,t){return this.http.post(`${this.host}/${e}/checkout`,{couponData:t})}}
        ''')
        self.assertEqual(sorted(found), [("GET", "{base}/api/Cards"), ("GET", "{base}/api/Cards/{e}"),
                                         ("GET", "{base}/rest/basket/{e}"), ("POST", "{base}/api/Cards/"),
                                         ("POST", "{base}/rest/basket/{e}/checkout")])
        self.assertEqual(found[("POST", "{base}/rest/basket/{e}/checkout")].body_keys, ["couponData"])

    def test_third_party_addresses_are_hosts_not_endpoints(self):
        found, result = endpoints('const rpc={mainnet:"https://mainnet.rpc.example/v3",test:"https://test.rpc.example/v3"};')
        self.assertEqual((found, sorted(result.hosts)), ({}, ["https://mainnet.rpc.example", "https://test.rpc.example"]))

    def test_base_constant_is_filled_in(self):
        found, _ = endpoints('const K="/api/research/returns";function a(e){return q(K+"/"+e.id+"/json")}')
        self.assertIn(("?", "/api/research/returns/{id}/json"), found)

    def test_routes_graphql_hosts_sockets_secrets(self):
        _, result = endpoints('''
            R=[{path:"/orders/:id",component:O},{path:"admin",loadChildren:()=>import("./a.js")}];
            q=`query Orders($n:Int){orders{id}}`; m="mutation Cancel($id:ID!){cancel(id:$id)}";
            w=new WebSocket("wss://live.shop.example/feed"); a="https://api.shop.example/v1/users";
            k="AKIAIOSFODNN7EXAMPLE"; cfg={clientSecret:"z9f2c1e77a04b5d3e8"};
        ''')
        self.assertEqual(sorted(result.routes), ["/orders/:id", "admin"])
        self.assertEqual(sorted(result.graphql), [("mutation", "Cancel"), ("query", "Orders")])
        self.assertEqual(sorted(result.hosts), ["https://api.shop.example", "wss://live.shop.example"])
        self.assertEqual(sorted(s["type"] for s in result.secrets), ["AWS access key ID", "value assigned to 'clientSecret'"])
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", json.dumps(result.secrets))

    def test_demo_bundle(self):
        result = scan_paths([os.path.join(ROOT, "examples")])
        keys = {(e.method, e.path) for e in result.endpoints.values()}
        for expected in [("PUT", "{base}/users/{t}/roles"), ("GET", "{base}/me"), ("POST", "/api/orders/{t}/refund"),
                         ("GET", "/api/invoices/{t}/pdf?download=1"), ("POST", "/api/reports/export"),
                         ("PATCH", "/api/profile/avatar"), ("DELETE", "/api/admin/users/{t}"),
                         ("SSE", "/api/notifications/stream"), ("WS", "wss://live.shop-demo.example/updates")]:
            self.assertIn(expected, keys)


SITE = {
    "index.html": '<html><head><script src="/static/js/main.abc.js"></script></head><body><script>var boot="/api/boot"'
                  ';fetch(boot)</script></body></html>',
    "static/js/main.abc.js": '(()=>{var r={};r.p="/";r.u=e=>"static/js/"+e+"."+{71:"9f8e",82:"1a2b"}[e]+".chunk.js";'
                             'fetch("/api/session")})();\n//# sourceMappingURL=main.abc.js.map',
    "static/js/71.9f8e.chunk.js": 'x.http.post("/api/admin/impersonate",{userId:e})',
    "static/js/82.1a2b.chunk.js": 'import("./lazy-K3J2.js");fetch("/api/reports")',
    "static/js/lazy-K3J2.js": 'fetch(`/api/lazy/${id}`)',
    "static/js/main.abc.js.map": json.dumps({"version": 3, "sources": ["webpack://app/./src/billing.ts",
                                                                      "webpack://app/./node_modules/x/i.js"],
                                             "sourcesContent": ["export const pay=(invoiceId)=>http.post(`/api/billing/"
                                                                "${invoiceId}/pay`,{amount,currency})",
                                                                "fetch('/api/from-a-library')"]}),
}


class FetchAndScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = tempfile.mkdtemp()
        for name, text in SITE.items():
            path = os.path.join(cls.site, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as handle:
                handle.write(text)
        handler = partial(SimpleHTTPRequestHandler, directory=cls.site)
        handler.log_message = lambda *a: None
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}/"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def test_webpack_chunk_names(self):
        names, public = webpack_chunks('o.p="/app/";o.u=function(e){return"js/"+({12:"about",34:"admin"}[e]||e)+"."+'
                                       '{12:"0a1b",34:"2c3d"}[e]+".js"}')
        self.assertEqual((names, public), (["js/about.0a1b.js", "js/admin.2c3d.js"], "/app/"))

    def test_fetch_then_scan(self):
        work = tempfile.mkdtemp()
        files, out = os.path.join(work, "files"), os.path.join(work, "out")
        self.assertEqual(cli.main(["fetch", self.url, "-o", files, "--rate", "0"]), 0)
        saved = sorted(n for _, _, names in os.walk(files) for n in names)
        self.assertEqual(saved, ["71.9f8e.chunk.js", "82.1a2b.chunk.js", "index.html", "lazy-K3J2.js", "main.abc.js",
                                 "main.abc.js.map"])
        self.assertEqual(cli.main(["scan", files, "-o", out, "--authz-matrix", "--base-url", "https://app.example"]), 0)
        report = json.load(open(os.path.join(out, "endpoints.json")))
        found = {(e["method"], e["path"]): e for e in report["endpoints"]}
        for expected in [("GET", "/api/session"), ("POST", "/api/admin/impersonate"), ("GET", "/api/reports"),
                         ("GET", "/api/lazy/{id}"), ("POST", "/api/billing/{invoiceId}/pay")]:
            self.assertIn(expected, found)
        self.assertEqual(found[("POST", "/api/billing/{invoiceId}/pay")]["body_keys"], ["amount", "currency"])
        self.assertNotIn(("GET", "/api/from-a-library"), found)
        requests = json.load(open(os.path.join(out, "authz-requests.json")))
        self.assertEqual(sorted(r["url"] for r in requests), ["https://app.example/api/boot",       # var boot=...; fetch(boot)
                                                              "https://app.example/api/reports",
                                                              "https://app.example/api/session"])
        self.assertIn("/api/admin/impersonate", open(os.path.join(out, "endpoints.md")).read())
        self.assertIn("POST,/api/admin/impersonate", open(os.path.join(out, "endpoints.csv")).read())
        page = open(os.path.join(out, "endpoints.html")).read()
        self.assertIn("<td class='m POST'>POST</td><td><code>/api/admin/impersonate</code>", page)



class NotPaths(unittest.TestCase):
    def test_names_from_documents_are_not_endpoints(self):
        from spamap.analyze import Result, scan_text
        result = Result()
        scan_text('function c(e){return e.get("/xdp:xdp")?1:2} http.get("/api/items:batchGet"); http.get("/api/x")',
                  "lib.js", result)
        paths = {e.path for e in result.endpoints.values()} if isinstance(result.endpoints, dict) else \
            {e.path if hasattr(e, "path") else e["path"] for e in result.endpoints}
        self.assertNotIn("/xdp:xdp", paths)
        self.assertIn("/api/items:batchGet", paths)
        self.assertIn("/api/x", paths)

if __name__ == "__main__":
    unittest.main()


class GuessesNextToCalls(unittest.TestCase):
    """A guess on a path is dropped only when a call with a matching method confirms it (report, 19 Dec 2026)."""

    def found(self, js):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "app.js"), "w") as handle:
            handle.write(js)
        return {(e.method, e.path) for e in scan_paths([folder]).endpoints.values()}

    def test_post_guess_survives_get_call(self):
        got = self.found('fetch("/api/orders");apiSend("/api/orders",{item:1});')
        self.assertIn(("GET", "/api/orders"), got)
        self.assertIn(("POST?", "/api/orders"), got)

    def test_get_guess_survives_post_call(self):
        got = self.found('fetch("/api/orders",{method:"POST"});apiGet("/api/orders");')
        self.assertIn(("POST", "/api/orders"), got)
        self.assertIn(("GET?", "/api/orders"), got)

    def test_matching_call_replaces_the_guess(self):
        got = self.found('fetch("/api/orders");apiGet("/api/orders");')
        self.assertEqual({k for k in got if k[1] == "/api/orders"}, {("GET", "/api/orders")})
