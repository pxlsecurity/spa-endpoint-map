/* A hand-made bundle in the style of a minified single-page application. Used by the README and the tests. */
(()=>{"use strict";var r={p:"/"};const A="https://api.shop-demo.example/v2",S="wss://live.shop-demo.example/updates";
class U{constructor(t){this.http=t,this.baseUrl=A}
me(){return this.http.get(this.baseUrl+"/me")}
list(t){return this.http.get(this.baseUrl+"/users?page="+t)}
one(t){return this.http.get(`${this.baseUrl}/users/${t.userId}`)}
roles(t,e){return this.http.put(this.baseUrl+"/users/"+encodeURIComponent(t)+"/roles",{roles:e,notify:!0})}
remove(t){return this.http.delete("/api/admin/users/".concat(t))}}
const o=async(t,e)=>{const n=await fetch("/api/orders/"+t+"/refund",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(e)});return n.json()},
h=()=>fetch("/api/orders"),
i=t=>fetch(`/api/invoices/${t}/pdf?download=1`),
a=t=>axios({url:"/api/reports/export",method:"post",data:t}),
x=new XMLHttpRequest;x.open("PATCH","/api/profile/avatar",!0);
const s=new WebSocket(S),d=new EventSource("/api/notifications/stream");
const g=`query OrderHistory($first:Int){orders(first:$first){id total}}`,m=`mutation CancelOrder($id:ID!){cancelOrder(id:$id){ok}}`;
const c={internalApi:"/internal/feature-flags",legacy:"/rest/v1/legacy/customers"};
const R=[{path:"/",component:H},{path:"/orders/:id",component:O},{path:"admin/users",loadChildren:()=>import("./admin-K3J2.js"),canActivate:[G]},{path:"/login",element:L}];
const k={mapsKey:"AIzaSyD-lab0000000000000000000000000000",clientSecret:"lab9f2c1e77a04b5d3e8"};
const z="application/json",w="http://www.w3.org/2000/svg",q="/static/img/logo.svg";
//# sourceMappingURL=demo-bundle.js.map
})();
