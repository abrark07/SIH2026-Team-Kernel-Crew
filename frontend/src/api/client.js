import axios from "axios";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000";

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
    ...(import.meta.env.VITE_API_KEY && {
      Authorization: `Bearer ${import.meta.env.VITE_API_KEY}`,
    }),
  },
});

export default apiClient;
