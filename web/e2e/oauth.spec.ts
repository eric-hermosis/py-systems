import { expect, test } from "@playwright/test"
import { once } from "node:events"
import { readFileSync } from "node:fs"
import { createServer } from "node:https"
import { createHash, randomBytes } from "node:crypto"

const callback = "https://127.0.0.1:8101/callback"
const reports = createServer({
  key: readFileSync("../.local/key.pem"), cert: readFileSync("../.local/cert.pem"),
}, (_request, response) => {
  response.writeHead(200, {"Content-Type": "text/html"})
  response.end("<title>Reports</title><p>Return to reports</p>")
})

test.beforeAll(async () => {
  reports.listen(8101, "127.0.0.1")
  await once(reports, "listening")
})

test.afterAll(() => {
  reports.close()
  reports.closeAllConnections()
})

test("the browser approves a single organization for a public PKCE client", async ({ page, request }) => {
  await page.goto("/sign-in")
  await page.getByLabel("Username").fill("aisha")
  await page.getByLabel("Password", {exact: true}).fill("password")
  await page.getByRole("button", {name: "Sign in"}).click()
  await expect(page).toHaveURL(/account$/)
  const [{ id }] = await (await page.request.get("/api/organizations")).json()
  const verifier = randomBytes(32).toString("base64url")
  const state = randomBytes(32).toString("base64url")
  const params = new URLSearchParams({
    client_id: "reports", response_type: "code", redirect_uri: callback, scope: "members.read",
    state, organization_id: id, code_challenge_method: "S256",
    code_challenge: createHash("sha256").update(verifier).digest("base64url"),
  })
  await page.goto("https://127.0.0.1:8101/")
  await page.evaluate(url => {
    const link = document.createElement("a")
    link.href = url
    link.textContent = "Connect"
    document.body.append(link)
  }, "https://localhost:8100/oauth/authorize?" + params)
  await page.getByRole("link", {name: "Connect"}).click()
  await page.getByRole("link", {name: "Continue to review access"}).click()
  await expect(page.getByRole("heading", {name: /Allow Reports/})).toBeVisible()
  await page.getByRole("button", {name: "Allow access"}).click()
  await expect(page).toHaveTitle("Reports")
  const query = new URL(page.url()).searchParams
  expect(query.get("state")).toBe(state)
  expect(query.get("iss")).toBe("https://localhost:8100")
  const exchange = await request.post("/oauth/token", { form: {
    grant_type: "authorization_code", client_id: "reports", redirect_uri: callback,
    code: query.get("code")!, code_verifier: verifier,
  } })
  expect(exchange.status()).toBe(200)
  const issued = await exchange.json()
  expect(issued.refresh_token).toBeUndefined()
  const headers = { Authorization: "Bearer " + issued.access_token }
  const directory = await request.get(`/api/organizations/${id}/members`, { headers })
  expect(directory.status()).toBe(200)
  expect((await directory.json()).every((item: {status: string}) => item.status === "active")).toBe(true)
})
