// dashboard.js: trips for everyone, a login popup when a visitor tries to book.
const TOKEN_KEY = "seatdesk_token";

const messageEl = document.getElementById("message");
const authMessage = document.getElementById("auth-message");
const tripList = document.getElementById("trip-list");
const modal = document.getElementById("auth-modal");
const modalTitle = document.getElementById("modal-title");
const navGuest = document.getElementById("nav-guest");
const navUser = document.getElementById("nav-user");
const userName = document.getElementById("user-name");
const roleLabel = document.getElementById("role-label");
const signinForm = document.getElementById("signin-form");
const registerForm = document.getElementById("register-form");
const tabSignin = document.getElementById("tab-signin");
const tabRegister = document.getElementById("tab-register");
const bookingsPanel = document.getElementById("bookings-panel");
const bookingList = document.getElementById("booking-list");

// The booking a visitor asked for before signing in; it continues after sign-in.
let pendingBooking = null;

function setMessage(text, kind) {
  messageEl.textContent = text;
  messageEl.className = kind || "";
}

function setAuthMessage(text, kind) {
  authMessage.textContent = text;
  authMessage.className = kind || "";
}

// The API's error text when it is a string; validation errors come back as a list.
function detailText(data, fallback) {
  return data && typeof data.detail === "string" ? data.detail : fallback;
}

/* ---------- navbar ---------- */

function updateNav(user) {
  if (user) {
    navGuest.classList.add("hidden");
    navUser.classList.remove("hidden");
    userName.textContent = user.full_name;
    roleLabel.textContent = user.role.charAt(0).toUpperCase() + user.role.slice(1);
  } else {
    navGuest.classList.remove("hidden");
    navUser.classList.add("hidden");
    roleLabel.textContent = "Corridor booking desk";
  }
  // Only passengers have bookings of their own to manage.
  const isPassenger = Boolean(user) && user.role === "passenger";
  bookingsPanel.classList.toggle("hidden", !isPassenger);
  if (isPassenger) {
    loadBookings();
  } else {
    bookingList.replaceChildren();
  }
}

// Ask the API who the token belongs to; a bad or expired token is removed.
function loadUser() {
  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) {
    updateNav(null);
    return Promise.resolve(null);
  }
  return apiRequest("GET", "/auth/me", token)
    .then(function (result) {
      if (result.status === 200) {
        updateNav(result.data);
        return result.data;
      }
      localStorage.removeItem(TOKEN_KEY);
      updateNav(null);
      return null;
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
      updateNav(null);
      return null;
    });
}

/* ---------- login popup ---------- */

function showTab(name) {
  const registering = name === "register";
  tabSignin.classList.toggle("active", !registering);
  tabRegister.classList.toggle("active", registering);
  signinForm.classList.toggle("hidden", registering);
  registerForm.classList.toggle("hidden", !registering);
  // Carry the typed email over to the other tab.
  const from = registering ? document.getElementById("signin-email") : document.getElementById("reg-email");
  const to = registering ? document.getElementById("reg-email") : document.getElementById("signin-email");
  if (from.value && !to.value) {
    to.value = from.value;
  }
  setAuthMessage("", "");
}

function openModal(tab, title) {
  modalTitle.textContent = title;
  modal.classList.remove("hidden");
  showTab(tab);
  const firstInput = tab === "register" ? document.getElementById("reg-name") : document.getElementById("signin-email");
  firstInput.focus();
}

function closeModal() {
  modal.classList.add("hidden");
  pendingBooking = null;
}

tabSignin.addEventListener("click", function () { showTab("signin"); });
tabRegister.addEventListener("click", function () { showTab("register"); });
document.getElementById("modal-close").addEventListener("click", closeModal);
document.getElementById("open-signin").addEventListener("click", function () { openModal("signin", "Sign in"); });
document.getElementById("open-register").addEventListener("click", function () { openModal("register", "Create your account"); });

modal.addEventListener("click", function (event) {
  if (event.target === modal) {
    closeModal();
  }
});

document.addEventListener("keydown", function (event) {
  if (event.key === "Escape" && !modal.classList.contains("hidden")) {
    closeModal();
  }
});

// After sign-in or registration: store the token, close the popup, continue any booking.
function finishAuth(token) {
  localStorage.setItem(TOKEN_KEY, token);
  const pending = pendingBooking;
  closeModal();
  return loadUser().then(function (user) {
    if (user && pending) {
      return createBooking(pending.tripId, pending.seats);
    }
    if (user) {
      setMessage("Logged in as " + user.email, "success");
    }
  });
}

signinForm.addEventListener("submit", function (event) {
  event.preventDefault();
  const email = document.getElementById("signin-email").value.trim();
  const password = document.getElementById("signin-password").value;
  apiRequest("POST", "/auth/login", null, { email: email, password: password })
    .then(function (result) {
      if (result.status === 200) {
        return finishAuth(result.data.access_token);
      }
      setAuthMessage(detailText(result.data, "Login failed"), "error");
    })
    .catch(function () {
      setAuthMessage("Could not reach SeatDesk", "error");
    });
});

registerForm.addEventListener("submit", function (event) {
  event.preventDefault();
  const fullName = document.getElementById("reg-name").value.trim();
  const email = document.getElementById("reg-email").value.trim();
  const password = document.getElementById("reg-password").value;
  if (!fullName || !email) {
    setAuthMessage("Please fill in your name and email", "error");
    return;
  }
  if (password.length < 8) {
    setAuthMessage("Password must be at least 8 characters", "error");
    return;
  }
  if (new TextEncoder().encode(password).length > 72) {
    setAuthMessage("Password must be at most 72 bytes", "error");
    return;
  }
  apiRequest("POST", "/auth/register", null, { email: email, password: password, full_name: fullName })
    .then(function (result) {
      if (result.status === 201) {
        return finishAuth(result.data.access_token);
      }
      setAuthMessage(detailText(result.data, "Please check the details you entered"), "error");
    })
    .catch(function () {
      setAuthMessage("Could not reach SeatDesk", "error");
    });
});

document.getElementById("logout-btn").addEventListener("click", function () {
  localStorage.removeItem(TOKEN_KEY);
  updateNav(null);
  setMessage("You are logged out", "success");
});

/* ---------- trips ---------- */

function maxFareIsValid(value) {
  return value === "" || (/^\d+$/.test(value) && Number(value) > 0);
}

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

    [trip.operator + " - " + trip.bus_type, trip.departure_at, "INR " + trip.fare_inr,
     trip.seats_left + " seats left"].forEach(function (line) {
      const p = document.createElement("p");
      p.textContent = line;
      card.appendChild(p);
    });

    const actions = document.createElement("div");
    actions.className = "card-actions";

    const select = document.createElement("select");
    select.className = "seat-select";
    select.setAttribute("aria-label", "Number of seats");
    for (let n = 1; n <= 6; n++) {
      const option = document.createElement("option");
      option.value = n;
      option.textContent = n === 1 ? "1 seat" : n + " seats";
      select.appendChild(option);
    }
    actions.appendChild(select);

    const button = document.createElement("button");
    button.className = "book-btn";
    button.setAttribute("data-trip-id", trip.id);
    button.textContent = "Book";
    actions.appendChild(button);

    card.appendChild(actions);
    tripList.appendChild(card);
  });
}

// announce = true shows "<total> trips found"; the reload after a booking passes false.
function loadTrips(announce) {
  const maxFare = document.getElementById("max-fare").value.trim();
  if (!maxFareIsValid(maxFare)) {
    setMessage("Max fare must be a positive whole number", "error");
    return Promise.resolve();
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

document.getElementById("search-form").addEventListener("submit", function (event) {
  event.preventDefault();
  loadTrips(true);
});

/* ---------- booking ---------- */

function createBooking(tripId, seats) {
  const token = localStorage.getItem(TOKEN_KEY);
  return apiRequest("POST", "/bookings", token, { trip_id: tripId, seats: seats })
    .then(function (result) {
      if (result.status === 201) {
        const text = "Seat held: booking #" + result.data.id + ", INR " + result.data.amount_inr;
        // Reload the cards without a message, then write the booking message last.
        loadBookings();
        return loadTrips(false).then(function () {
          setMessage(text, "success");
        });
      }
      if (result.status === 401) {                  // the token expired: sign in again
        localStorage.removeItem(TOKEN_KEY);
        updateNav(null);
        openModal("signin", "Your session ended. Please sign in again");
        pendingBooking = { tripId: tripId, seats: seats };
        return;
      }
      setMessage(detailText(result.data, "Please check the number of seats"), "error");
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
    });
}

// Event delegation: ONE click listener on #trip-list for every book button.
tripList.addEventListener("click", function (event) {
  const target = event.target;
  if (!target.classList.contains("book-btn")) {
    return;
  }
  const tripId = Number(target.getAttribute("data-trip-id"));
  const seats = Number(target.parentElement.querySelector(".seat-select").value);
  if (!localStorage.getItem(TOKEN_KEY)) {
    openModal("signin", "Please sign in to book");
    pendingBooking = { tripId: tripId, seats: seats };
    return;
  }
  createBooking(tripId, seats);
});

/* ---------- start ---------- */
/* ---------- my bookings (passengers) ---------- */

function statusLabel(status) {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

// Booking cards are built with createElement and textContent only, never innerHTML.
function renderBookings(bookings, trips) {
  bookingList.replaceChildren();
  if (bookings.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "You have no bookings yet";
    bookingList.appendChild(empty);
    return;
  }
  bookings.forEach(function (booking) {
    const trip = trips[booking.trip_id];
    const card = document.createElement("article");
    card.className = "booking-card";

    const head = document.createElement("div");
    head.className = "booking-head";
    const title = document.createElement("strong");
    title.textContent = trip ? trip.origin + " to " + trip.destination : "Trip " + booking.trip_id;
    const chip = document.createElement("span");
    chip.className = "chip status-" + booking.status;
    chip.textContent = statusLabel(booking.status);
    head.appendChild(title);
    head.appendChild(chip);
    card.appendChild(head);

    const seatsText = booking.seats === 1 ? "1 seat" : booking.seats + " seats";
    const lines = ["Booking #" + booking.id + ", " + seatsText + ", INR " + booking.amount_inr];
    if (trip) {
      lines.push("Departs " + trip.departure_at);
    }
    lines.forEach(function (line) {
      const p = document.createElement("p");
      p.textContent = line;
      card.appendChild(p);
    });

    // Only held and confirmed bookings can be changed by the passenger.
    if (booking.status === "held" || booking.status === "confirmed") {
      const actions = document.createElement("div");
      actions.className = "booking-actions";
      if (booking.status === "held") {
        const pay = document.createElement("button");
        pay.className = "btn btn-primary btn-small";
        pay.setAttribute("data-action", "pay");
        pay.setAttribute("data-booking-id", booking.id);
        pay.textContent = "Pay now";
        actions.appendChild(pay);
      }
      const cancel = document.createElement("button");
      cancel.className = "btn btn-cancel btn-small";
      cancel.setAttribute("data-action", "cancel");
      cancel.setAttribute("data-booking-id", booking.id);
      cancel.textContent = booking.status === "held" ? "Cancel" : "Cancel booking";
      actions.appendChild(cancel);
      card.appendChild(actions);
    }
    bookingList.appendChild(card);
  });
}

// Load this passenger's bookings (newest first), plus the trip of each one for its route name.
function loadBookings() {
  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) {
    return Promise.resolve();
  }
  return apiRequest("GET", "/bookings?limit=50", token)
    .then(function (result) {
      if (result.status !== 200) {
        bookingList.replaceChildren();
        return;
      }
      const bookings = result.data.items.slice().reverse();
      const tripIds = Array.from(new Set(bookings.map(function (b) { return b.trip_id; })));
      return Promise.all(tripIds.map(function (id) { return apiRequest("GET", "/trips/" + id); }))
        .then(function (responses) {
          const trips = {};
          responses.forEach(function (r) {
            if (r.status === 200) {
              trips[r.data.id] = r.data;
            }
          });
          renderBookings(bookings, trips);
        });
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
    });
}

// Pay or cancel: refresh the bookings and the trip cards, then show the message last.
function changeBooking(action, bookingId) {
  const token = localStorage.getItem(TOKEN_KEY);
  apiRequest("POST", "/bookings/" + bookingId + "/" + action, token)
    .then(function (result) {
      if (result.status === 401) {
        localStorage.removeItem(TOKEN_KEY);
        updateNav(null);
        openModal("signin", "Your session ended. Please sign in again");
        return;
      }
      if (result.status !== 200) {
        setMessage(detailText(result.data, "That did not work"), "error");
        return;
      }
      const text = action === "pay"
        ? "Booking #" + bookingId + " paid. It is now confirmed."
        : "Booking #" + bookingId + " cancelled. Refund: INR " + result.data.refund_inr;
      loadBookings();
      return loadTrips(false).then(function () {
        setMessage(text, "success");
      });
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
    });
}

// Event delegation: ONE click listener on #booking-list for every Pay and Cancel button.
bookingList.addEventListener("click", function (event) {
  const target = event.target;
  const action = target.getAttribute("data-action");
  if (action !== "pay" && action !== "cancel") {
    return;
  }
  changeBooking(action, Number(target.getAttribute("data-booking-id")));
});
loadUser();
loadTrips(true);