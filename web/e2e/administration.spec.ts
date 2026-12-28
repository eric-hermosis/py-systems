import { expect, test, type Page } from "@playwright/test"
import { readFileSync } from "node:fs"

const demoPassword = "password"
const guestPassword = "Maple trails at sunrise 42!"

test("Uvicorn loopback link opens the localhost sign-in page", async ({page}) => {
  await page.goto("https://127.0.0.1:8100/")
  await expect(page).toHaveURL("https://localhost:8100/sign-in")
  await expect(page.getByLabel("Username")).toBeVisible()
})

async function credentials(page: Page, username: string, enroll = false, password = demoPassword) {
  await page.goto(enroll ? "/sign-up" : "/sign-in")
  await page.getByLabel("Username").fill(username)
  await page.getByLabel("Password", { exact: true }).fill(password)
  await page.getByRole("button", { name: enroll ? "Create account" : "Sign in" }).click()
  await expect(page).toHaveURL(enroll ? /sign-in$/ : /account$/)
}

async function openWorkspace(page: Page, username: string, password = demoPassword) {
  await credentials(page, username, false, password)
  await page.getByText("Open workspace").click()
}

test("Eric can sign in with the advertised demo password", async ({page}) => {
  await page.goto("/sign-in")
  await expect(page.locator(".demo code").last()).toHaveText(demoPassword)
  await openWorkspace(page, "eric")
  await expect(page.getByText("Marcus Chen")).toBeVisible()
})

test("directory, enrollment, access changes and audit", async ({page, browser}) => {
  const errors: string[] = []
  page.on("pageerror", error => errors.push(error.message))
  page.on("console", event => { if (event.type() === "error") console.log(event.text()) })
  await page.setViewportSize({ width: 1440, height: 1030 })
  await openWorkspace(page, "gonzalo")
  await expect(page.getByText("Marcus Chen")).toBeVisible()
  await page.screenshot({ path: "test-results/members.png", fullPage: true })
  await page.getByLabel("Search members").fill("nina")
  await expect(page.getByText("Marcus Chen")).not.toBeVisible()
  await page.getByLabel("Clear search").click()
  await page.getByRole("button", {name: "Invite member"}).click()
  await page.getByLabel("Full name").fill("Alex Taylor")
  await page.getByLabel("Email address").fill("alex@example.org")
  await page.getByRole("button", {name:"Create invitation"}).click()
  await expect(page.getByText("alex@example.org")).toBeVisible()
  const inbox = readFileSync("../.local/browser-inbox", "utf8")
  const code = readFileSync(inbox, "utf8").trim().split(" ").at(-1)!

  const guest = await browser.newPage({ignoreHTTPSErrors:true, baseURL:"https://localhost:8100"})
  await credentials(guest, "alex", true, guestPassword)
  await openWorkspace(guest, "alex", guestPassword)
  await guest.getByLabel("Invitation code").fill(code)
  await guest.getByRole("button", {name:"Join organization"}).click()
  await expect(guest.getByText("Marcus Chen")).toBeVisible()
  await expect(guest.getByRole("button", {name:"Invite member"})).toHaveCount(0)

  await page.getByRole("link", {name:"Members", exact:true}).click()
  await page.getByLabel("Search members").fill("alex")
  const manage = page.getByLabel("Manage Alex Taylor")
  await manage.click()
  await page.getByText("Suspend access").click()
  await page.getByRole("dialog").getByRole("button",{name:"Suspend access"}).click()
  await expect(page.locator("tbody").getByText("suspended", {exact:true})).toBeVisible()
  await guest.reload()
  await expect(guest.getByText("Workspace unavailable")).toBeVisible()
  await manage.click()
  await page.getByText("Restore access").click()
  await page.getByRole("dialog").getByRole("button",{name:"Restore access"}).click()
  await expect(page.getByRole("dialog")).toHaveCount(0)
  await guest.reload()
  await expect(guest.getByText("Marcus Chen")).toBeVisible()
  await guest.close()
  await page.getByText("Activity log").click()
  await expect(page.getByText(/Restored access/)).toBeVisible()
  expect(errors).toEqual([])
})

test("mobile directory and organization switch", async ({page}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openWorkspace(page, "gonzalo")
  await expect(page.getByText("Marcus Chen")).toBeVisible()
  await page.screenshot({ path: "test-results/narrow.png" })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByLabel("Toggle navigation").click()
  await page.getByLabel("Switch organization").click()
  await page.getByText("Cedar Works").click()
  await expect(page.getByText("gonzalo@cedar.example")).toBeVisible()
})

test("authentication forms work without JS", async ({browser}) => {
  const page = await browser.newPage({ javaScriptEnabled:false, ignoreHTTPSErrors:true, baseURL:"https://localhost:8100" })
  await credentials(page, "marcus")
  await page.getByRole("button", { name:"Sign out" }).click()
  await expect(page).toHaveURL(/sign-in$/)
  await page.close()
})

test("role changes, roster removal, ownership transfer and CSP boundaries", async ({page}) => {
  await page.goto("/sign-in")
  await page.screenshot({ path: "test-results/sign-in.png", fullPage: true })
  const login = await page.request.get("/sign-in")
  expect(login.headers()["content-security-policy"]).not.toContain("script-src")
  await openWorkspace(page, "gonzalo")
  await expect(page.getByText("Marcus Chen")).toBeVisible()
  await page.reload()
  await expect(page.getByText("Marcus Chen")).toBeVisible()
  await page.getByLabel("Manage Eric Reyes").click()
  await page.getByText("Change role").click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Role").selectOption("Auditor")
  await dialog.getByRole("button", {name:"Change role"}).click()
  await expect(page.getByRole("row").filter({hasText:"Eric Reyes"})).toContainText("Auditor")
  await page.getByLabel("Manage Eric Reyes").click()
  await page.getByText("Remove access").click()
  await dialog.getByRole("button", {name:"Remove access"}).click()
  await expect(page.getByRole("row").filter({hasText:"Eric Reyes"})).toContainText("removed")

  await page.getByRole("link", {name:"Organization", exact:true}).click()
  await page.getByLabel("New owner").selectOption({label:"Marcus Chen (marcus@juniper.example)"})
  await page.getByRole("button", {name:"Transfer ownership"}).click()
  await dialog.getByRole("button", {name:"Transfer ownership"}).click()
  await expect(page.getByRole("main").getByText("Marcus Chen", {exact:true})).toBeVisible()
  await expect(page.getByLabel("New owner")).toHaveCount(0)
})
