const API = "http://127.0.0.1:8001";

export async function registerUser(username, email, password) {
  const response = await fetch(`${API}/api/auth/register`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      username,
      email,
      password,
    }),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "Registration failed");
  }

  return data;
}

export async function loginUser(email, password) {
  const response = await fetch(`${API}/api/auth/login`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      email,
      password,
    }),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "Login failed");
  }

  const token = data.token || data.access_token;

  if (!token) {
    throw new Error("Login succeeded, but the server did not return an authentication token.");
  }

  localStorage.setItem("krikbuzz_token", token);
  localStorage.setItem("krikbuzz_user", JSON.stringify(data.user));

  return data;
}

export async function getMyProfile() {
  const token = localStorage.getItem("krikbuzz_token");

  if (!token) {
    throw new Error("Please log in first");
  }

  const response = await fetch(`${API}/api/auth/me`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "Unable to get profile");
  }

  return data.user;
}

export function logoutUser() {
  localStorage.removeItem("krikbuzz_token");
  localStorage.removeItem("krikbuzz_user");
}