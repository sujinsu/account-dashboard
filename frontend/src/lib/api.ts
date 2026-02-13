import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"
});

export type LoginPayload = {
  username: string;
  password: string;
};

export const login = async (payload: LoginPayload): Promise<string> => {
  const body = new URLSearchParams();
  body.set("username", payload.username);
  body.set("password", payload.password);

  const response = await api.post("/api/v1/auth/login", body, {
    headers: { "Content-Type": "application/x-www-form-urlencoded" }
  });
  return response.data.access_token as string;
};

export const fetchMe = async (token: string): Promise<{ email: string; full_name: string }> => {
  const response = await api.get("/api/v1/auth/me", {
    headers: { Authorization: `Bearer ${token}` }
  });
  return response.data;
};
