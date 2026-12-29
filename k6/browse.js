// A light mix of the pages a manager reads during the day.
import http from "k6/http";
import { check, sleep } from "k6";
import { login } from "./login.js";

export const options = {
  vus: Number(__ENV.VUS || 10),
  duration: __ENV.DURATION || "15s",
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"],
  thresholds: { http_req_failed: ["rate<0.01"], checks: ["rate>0.99"] },
};

export const setup = login;

const PATHS = ["/requests", "/purchase-orders", "/budgets", "/api/v1/suppliers"];

export default function (session) {
  for (const path of PATHS) {
    const response = http.get(`${session.url}${path}`, { ...session.params, redirects: 0 });
    check(response, { "status is 200": (r) => r.status === 200 });
    sleep(0.2);
  }
}
