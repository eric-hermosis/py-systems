// @vitest-environment jsdom
import { test, expect } from "vitest"
import { MemoryRouter } from "react-router-dom"
import { render, fireEvent } from "@testing-library/react"
import { Directory } from "./Directory"
import type { Member, Workspace } from "../api/client"

test("search and status filters intersect and reset pagination", () => {
  const members: Member[] = Array.from({length: 10}, (_, i) => ({
    id: String(i), name: "Name " + i, email: i + "@example.org", status: i === 9 ? "suspended" : "active",
    role: "Member", joined_at: new Date().toISOString(),
  }))
  const data: Workspace = {
    members, current: members[0], name: "Example", assignable: [], permissions: ["members.manage"],
    invitations: [], activity: [], roles: { Member: [] },
  }
  const view = render(<MemoryRouter><Directory data={data} open={() => {}}/></MemoryRouter>)
  fireEvent.click(view.getByLabelText("Next page"))
  expect(view.getByText("Name 9")).toBeTruthy()
  fireEvent.change(view.getByLabelText("Search members"), { target: { value: "8@" } })
  expect(view.getByText("Name 8")).toBeTruthy()
  fireEvent.click(view.getByRole("button", { name:/Suspended/ }))
  expect(view.getByText(/No members match/)).toBeTruthy()
})
