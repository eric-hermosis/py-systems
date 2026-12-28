import createClient from "openapi-fetch"
import { QueryClient } from "@tanstack/react-query"
import type { components, paths } from "./schema"

type Models = components["schemas"]
export type Workspace = Models["Workspace"]
export type Member = Models["Member"]
export type Change = Models["Change"]
export type Summary = Models["Summary"]
export type Invite = Models["Invite"]

export const cache = new QueryClient({
  defaultOptions: {
    queries: { retry: false, refetchOnWindowFocus: false, gcTime: 0 },
    mutations: { retry: false },
  },
})

function expired(): never {
  cache.clear()
  window.location.replace("/sign-in")
  throw new Error("Sign in again to continue.")
}

let csrf = ""
export async function startSession(): Promise<string> {
  const response = await fetch("/account", { headers: { Accept: "application/json" } })
  if (response.status === 401) expired()
  const challenge = response.headers.get("X-CSRF-Token")
  if (!response.ok || !challenge) throw new Error("Unable to open your session.")
  const account: { id: string } = await response.json()
  csrf = challenge
  return account.id
}

export class RequestError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export const api = createClient<paths>()
api.use({
  onRequest({ request }) {
    if (request.method !== "GET") request.headers.set("X-CSRF-Token", csrf)
    return request
  },
  async onResponse({ response }) {
    if (response.status === 401) expired()
    if (response.ok) return
    const body = await response.json().catch(() => ({}))
    const message = body.detail === "Invalid form token" ? "Your session changed. Reload before continuing."
      : response.status === 422 ? "Check the form values and try again."
      : typeof body.detail === "string" ? body.detail : "Request failed. Please try again."
    throw new RequestError(response.status, message)
  },
})

export async function organizations(): Promise<Summary[]> {
  const { data } = await api.GET("/api/organizations")
  return data!
}

export async function workspace(id: string): Promise<Workspace> {
  const { data } = await api.GET("/api/organizations/{id}", { params: { path: { id } } })
  return data!
}
