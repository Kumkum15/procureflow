import http from "k6/http";
import { fail } from "k6";

// Logs in once for the whole test, because login is rate limited.
export function login() {
  const url = __ENV.BASE_URL || "http://localhost:8000";
  const body = {
    email: __ENV.EMAIL || "manager@procureflow.example",
    password: __ENV.PASSWORD || fail("Set PASSWORD, for example: k6 run -e PASSWORD=... file.js"),
  };
  const response = http.post(`${url}/api/v1/auth/login`, JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
  });
  if (response.status !== 200) fail(`Login failed with status ${response.status}`);
  const token = response.cookies.access_token[0].value;
  return { url, params: { headers: { Cookie: `access_token=${token}` } } };
}
