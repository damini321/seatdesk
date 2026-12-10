// app.js: the page logic. It uses the functions from api.js.
const TOKEN_KEY = "seatdesk_token";

const messageEl = document.getElementById("message");
const tripList = document.getElementById("trip-list");
const searchForm = document.getElementById("search-form");
const loginForm = document.getElementById("login-form");

function setMessage(text, kind) {
  messageEl.textContent = text;
  messageEl.className = kind || "";
}

// The API's error text, when it is a string; otherwise a fallback.
function detailText(data, fallback) {
  return data && typeof data.detail === "string" ? data.detail : fallback;
}

function maxFareIsValid(value) {
  return value === "" || (/^\d+$/.test(value) && Number(value) > 0);
}

// Non-empty inputs, in the order origin, destination, max_fare.
function buildQuery() {
  const origin = document.getElementById("origin").value.trim();
  const destination = document.getElementById("destination").value.trim();
  const maxFare = document.getElementById("max-fare").value.trim();
  const parts = [];
  if (origin) { parts.push("origin=" + encodeURIComponent(origin)); }
  if (destination) { parts.push("destination=" + encodeURIComponent(destination)); }
  if (maxFare) { parts.push("max_fare=" + encodeURIComponent(maxFare)); }
  return parts.length ? "?" + parts.join("&") : "";
}

// Cards are built with createElement and textContent only, never innerHTML.
function renderTrips(items) {
  tripList.replaceChildren();
  if (items.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "No trips found";
    tripList.appendChild(empty);
    return;
  }
  items.forEach(function (trip) {
    const card = document.createElement("article");
    card.className = "trip-card";

    const title = document.createElement("h3");
    title.textContent = trip.origin + " to " + trip.destination;
    card.appendChild(title);

    const lines = [
      trip.operator + " - " + trip.bus_type,
      trip.departure_at,
      "INR " + trip.fare_inr,
      trip.seats_left + " seats left",
    ];
    lines.forEach(function (line) {
      const p = document.createElement("p");
      p.textContent = line;
      card.appendChild(p);
    });

    const button = document.createElement("button");
    button.className = "book-btn";
    button.setAttribute("data-trip-id", trip.id);
    button.textContent = "Book 1 seat";
    card.appendChild(button);

    tripList.appendChild(card);
  });
}

// announce = true: show "<total> trips found". The reload after a booking passes false.
function loadTrips(announce) {
  const maxFare = document.getElementById("max-fare").value.trim();
  if (!maxFareIsValid(maxFare)) {
    setMessage("Max fare must be a positive whole number", "error");
    return Promise.resolve();                      // no request is sent
  }
  return apiGetTrips(buildQuery())
    .then(function (data) {
      if (!data || !Array.isArray(data.items)) {
        setMessage(detailText(data, "Could not load trips"), "error");
        return;
      }
      renderTrips(data.items);
      if (announce) {
        setMessage(data.total + " trips found", "success");
      }
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
    });
}

searchForm.addEventListener("submit", function (event) {
  event.preventDefault();
  loadTrips(true);
});

loginForm.addEventListener("submit", function (event) {
  event.preventDefault();
  const email = document.getElementById("email").value.trim();
  const password = document.getElementById("password").value;
  apiLogin(email, password)
    .then(function (result) {
      if (result.status === 200) {
        localStorage.setItem(TOKEN_KEY, result.data.access_token);
        setMessage("Logged in as " + email, "success");
      } else {
        setMessage(detailText(result.data, "Login failed"), "error");
      }
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
    });
});

// Event delegation: ONE click listener on #trip-list for every book button.
tripList.addEventListener("click", function (event) {
  const target = event.target;
  if (!target.classList.contains("book-btn")) {
    return;
  }
  const tripId = Number(target.getAttribute("data-trip-id"));
  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) {
    setMessage("Please log in first", "error");    // no request is sent
    return;
  }
  apiCreateBooking(token, tripId)
    .then(function (result) {
      if (result.status === 201) {
        const text = "Seat held: booking #" + result.data.id + ", INR " + result.data.amount_inr;
        // Reload the cards without a message, then write the booking message last.
        return loadTrips(false).then(function () {
          setMessage(text, "success");
        });
      }
      setMessage(detailText(result.data, "Booking failed"), "error");
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
    });
});

// Run a search when the page loads.
loadTrips(true);