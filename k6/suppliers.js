// Load on the supplier list only. Used to compare the cache switched off and on.
import http from "k6/http";
import { check } from "k6";
import { login } from "./login.js";

export const options = {
  vus: Number(__ENV.VUS || 20),
  duration: __ENV.DURATION || "15s",
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"],
  thresholds: { http_req_failed: ["rate<0.01"], checks: ["rate>0.99"] },
};

export const setup = login;

export default function (session) {
  const response = http.get(`${session.url}/api/v1/suppliers?limit=100`, session.params);
  check(response, { "status is 200": (r) => r.status === 200 });
}
