export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const TOKEN_KEY = "twiggy_token";

export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";
export const DIETS: { value: Diet; label: string }[] = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-veg" },
];
export const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"] as const;
export const ALLERGEN_LABEL: Record<string, string> = {
  dairy: "Dairy",
  gluten: "Gluten",
  soy: "Soy",
  peanut: "Peanut",
  tree_nut: "Tree nuts",
  egg: "Egg",
  shellfish: "Shellfish",
};
export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

export type Profile = {
  diet: Diet;
  allergens: string[];
  city: string;
  budget: number;
  address_line: string | null;
  lat?: number;
  lng?: number;
};
export type User = { id: number; email: string; name: string | null; profile: Profile };

export type CartItem = {
  dish_id: string;
  name: string;
  qty: number;
  unit_price: number;
  line_total: number;
  allergens: string[];
  veg_type: string;
};
export type Cart = {
  restaurant_id: string | null;
  restaurant_name: string | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number | null;
  version: number;
  active_constraints: { diet: Diet; allergens: string[] };
};

export type OrderStatus = "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";
export type Order = {
  id: number;
  status: OrderStatus;
  restaurant_id: string;
  restaurant_name: string;
  items: { dish_id: string; name: string; qty: number; unit_price: number; line_total: number }[];
  total: number;
  eta_minutes: number;
  placed_at: string;
  estimated_delivery_at: string;
  timeline: { status: OrderStatus; at: string }[];
  can_cancel: boolean;
};

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}
/** Any change of token (sign in, sign out, expiry) also drops the tab's chat session and transcript. */
export function setToken(t: string | null) {
  window.sessionStorage.removeItem("twiggy_session");
  window.sessionStorage.removeItem("twiggy_msgs");
  if (t) window.localStorage.setItem(TOKEN_KEY, t);
  else window.localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function errorMessage(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    if (typeof b.message === "string") return b.message;
    if (typeof b.detail === "string") return b.detail;
    if (Array.isArray(b.detail) && b.detail.length) {
      const d = b.detail[0] as { loc?: unknown[]; msg?: string };
      const field = Array.isArray(d.loc) ? String(d.loc[d.loc.length - 1]) : "";
      return field ? `${field}: ${d.msg}` : String(d.msg);
    }
  }
  return `Request failed (${status})`;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401) setToken(null);
    throw new ApiError(res.status, errorMessage(body, res.status));
  }
  return body as T;
}

export const signup = (email: string, password: string, name: string, profile: Profile) =>
  api<{ token: string }>("/api/auth/signup", { method: "POST", body: JSON.stringify({ email, password, name, profile }) });
export const login = (email: string, password: string) =>
  api<{ token: string }>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
export const logout = () => api<void>("/api/auth/logout", { method: "POST" });
export const me = () => api<User>("/api/me");
export const saveProfile = (p: Profile) => api<Profile>("/api/profile", { method: "PUT", body: JSON.stringify(p) });
export const getCart = () => api<Cart>("/api/cart");
export const listOrders = () => api<Order[]>("/api/orders");
export const cancelOrder = (id: number) => api<Order>(`/api/orders/${id}/cancel`, { method: "POST" });

/** Send one recorded clip to Gemini; returns the transcript. The body is the raw audio, typed by the recorder. */
export const transcribe = (clip: Blob) =>
  api<{ text: string }>("/agent/transcribe", {
    method: "POST",
    body: clip,
    headers: { "Content-Type": clip.type || "audio/webm" },
  }).then((r) => r.text);

export const rupees =(n: number) => `₹${n.toLocaleString("en-IN")}`;
