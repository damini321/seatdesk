// api.js: the API base address and the functions that call fetch.
const API_BASE = "http://127.0.0.1:8000";

function apiGetTrips(query) {
  return fetch(API_BASE + "/trips" + query).then(res => res.json());
}

function postJson(path, body, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) {
    headers["Authorization"] = "Bearer " + token;
  }
  return fetch(API_BASE + path, {
    method: "POST",
    headers: headers,
    body: JSON.stringify(body),
  }).then(res => res.json().then(data => ({ status: res.status, data: data })));
}

function apiLogin(email, password) {
  return postJson("/auth/login", { email: email, password: password });
}

function apiCreateBooking(token, tripId) {
  return postJson("/bookings", { trip_id: tripId, seats: 1 }, token);
}