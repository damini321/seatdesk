// dash-api.js: one request helper for the dashboard (uses API_BASE from api.js).
function apiRequest(method, path, token, body) {
  const headers = {};
  if (token) {
    headers["Authorization"] = "Bearer " + token;
  }
  const options = { method: method, headers: headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  return fetch(API_BASE + path, options).then(function (res) {
    return res.json().then(function (data) {
      return { status: res.status, data: data };
    });
  });
}