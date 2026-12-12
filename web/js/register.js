// register.js: create an account, store the token, go straight to the dashboard.
const TOKEN_KEY = "seatdesk_token";

const registerForm = document.getElementById("register-form");
const messageEl = document.getElementById("message");

function setMessage(text, kind) {
  messageEl.textContent = text;
  messageEl.className = kind || "";
}

// The API's error text when it is a string; validation errors come back as a list.
function errorText(data) {
  if (data && typeof data.detail === "string") {
    return data.detail;
  }
  return "Please check the details you entered";
}

registerForm.addEventListener("submit", function (event) {
  event.preventDefault();
  const fullName = document.getElementById("full-name").value.trim();
  const email = document.getElementById("reg-email").value.trim();
  const password = document.getElementById("reg-password").value;

  if (!fullName || !email) {
    setMessage("Please fill in your name and email", "error");
    return;
  }
  if (password.length < 8) {
    setMessage("Password must be at least 8 characters", "error");
    return;
  }
  if (new TextEncoder().encode(password).length > 72) {
    setMessage("Password must be at most 72 bytes", "error");
    return;
  }

  postJson("/auth/register", { email: email, password: password, full_name: fullName })
    .then(function (result) {
      if (result.status === 201) {
        localStorage.setItem(TOKEN_KEY, result.data.access_token);
        window.location.href = "dashboard.html";
      } else {
        setMessage(errorText(result.data), "error");
      }
    })
    .catch(function () {
      setMessage("Could not reach SeatDesk", "error");
    });
});