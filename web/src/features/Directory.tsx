import { useEffect, useState } from "react"
import { useSearchParams } from "react-router-dom"
import {
  ArrowDown, ArrowUp, ArrowUpDown, ChevronDown, ChevronLeft, ChevronRight, Ellipsis,
  Filter, PauseCircle, PlayCircle, Search, ShieldCheck, UserMinus, X,
} from "lucide-react"
import { Avatar, date, Role } from "../ui/common"
import type { Member } from "../api/client"
import type { PageProps } from "./Actions"
import styles from "./Directory.module.css"

const size = 8
const tabs = ["All members", "Active", "Suspended", "Removed"]

export function Directory({ data, open }: PageProps) {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState("")
  const [menu, setMenu] = useState("")
  const canManage = data.permissions.includes("members.manage")
  const tab = canManage ? params.get("status") || tabs[0] : tabs[0]
  const role = params.get("role")
  const sort = params.get("sort")
  const filter = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (key !== "page") next.delete("page")
    setParams(next, { replace: true })
    setMenu("")
  }

  const matches = (item: Member, title: string) => title === tabs[0] || item.status === title.toLowerCase()
  const rows = data.members.filter(item => matches(item, tab) && (!role || item.role === role) &&
    (item.name + " " + item.email).toLowerCase().includes(search.trim().toLowerCase()))
  if (sort) rows.sort((a, b) => {
    const delta = sort.includes("name") ? a.name.localeCompare(b.name) : a.joined_at.localeCompare(b.joined_at)
    return sort.startsWith("-") ? -delta : delta
  })
  const total = Math.ceil(rows.length / size)
  const page = Math.max(1, Math.min(total, parseInt(params.get("page") || "1", 10) || 1))
  const start = (page - 1) * size

  useEffect(() => {
    if (!menu) return
    const dismiss = (event: Event) => {
      if (event.target instanceof Element && !event.target.closest("[data-actions]")) setMenu("")
    }
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setMenu("") }
    document.addEventListener("pointerdown", dismiss)
    document.addEventListener("keydown", escape)
    return () => {
      document.removeEventListener("pointerdown", dismiss)
      document.removeEventListener("keydown", escape)
    }
  }, [menu])

  function sortButton(field: string, title: string) {
    const Icon = sort === field ? ArrowUp : sort === "-" + field ? ArrowDown : ArrowUpDown
    return <button onClick={() => filter("sort", sort === field ? "-" + field : field)}>{title}<Icon size={13}/></button>
  }
  function actions(item: Member) {
    if (item.status === "removed" || !data.assignable.includes(item.role) || item.id === data.current.id) return
    return <div className={styles.actions} data-actions="">
      <button aria-label={`Manage ${item.name}`} className="ghost square" aria-expanded={menu === item.id}
        onClick={() => setMenu(menu === item.id ? "" : item.id)}><Ellipsis/></button>
      {menu === item.id && <div className={styles.menu} onClick={() => setMenu("")}>
        <button onClick={() => open({type:"role", member:item})}><ShieldCheck/>Change role</button>
        {item.status === "active"
          ? <button onClick={() => open({type:"suspend", member:item})}><PauseCircle/>Suspend access</button>
          : <button onClick={() => open({type:"restore", member:item})}><PlayCircle/>Restore access</button>}
        <button onClick={() => open({type:"remove", member:item})}><UserMinus/>Remove access</button>
      </div>}
    </div>
  }
  return <>
    {canManage && <div className={styles.tabs}>
      {tabs.map(title => <button key={title} aria-pressed={tab === title}
        onClick={() => filter("status", title === tabs[0] ? "" : title)}>
        {title}<span className="count">{data.members.filter(item => matches(item, title)).length}</span>
      </button>)}
    </div>}
    <div className={styles.tools}>
      <label className={styles.search}>
        <Search size={17}/>
        <input aria-label="Search members" value={search} placeholder="Search by name or email…"
          onChange={event => { setSearch(event.target.value); filter("page", "") }}/>
        {search && <button className="ghost square" onClick={() => setSearch("")} aria-label="Clear search"><X size={16}/></button>}
      </label>
      <label className={styles.filter}>
        <Filter size={15}/><span>{role || "All roles"}</span><ChevronDown size={15}/>
        <select aria-label="Filter by role" value={role || ""} onChange={event => filter("role", event.target.value)}>
          <option value="">All roles</option>
          {Object.keys(data.roles).map(item => <option key={item}>{item}</option>)}
        </select>
      </label>
    </div>
    <div className={styles.directory}>
      <table>
        <thead><tr>
          <th>{sortButton("name", "Member")}</th><th>Role</th><th>Status</th>
          <th>{sortButton("joined", "Date joined")}</th><th aria-label="Member actions"/>
        </tr></thead>
        <tbody>
          {rows.slice(start, start+size).map(item => <tr key={item.id}>
            <td><div className="row"><Avatar name={item.name}/>
              <div className="person"><b>{item.name}{item.id === data.current.id && <em>You</em>}</b><small>{item.email}</small></div></div>
            </td>
            <td><Role role={item.role}/></td>
            <td><span className={"badge " + item.status}>{item.status}</span></td>
            <td>{date(item.joined_at)}</td>
            <td>{actions(item)}</td>
          </tr>)}
        </tbody>
      </table>
      {!rows.length && <div className="empty">
        {search || role ? <><p>No members match these filters.</p>
          <button onClick={() => { setSearch(""); filter("role", "") }}>Clear filters</button></>
          : <p>No {tab.toLowerCase()} members.</p>}
      </div>}
      {rows.length > 0 && <div className={styles.pagination}>
        <span>Showing <b>{start+1}–{Math.min(start+size, rows.length)}</b> of <b>{rows.length}</b> members</span>
        <div className="row">
          <button aria-label="Previous page" disabled={page === 1} onClick={() => filter("page", String(page-1))}><ChevronLeft/></button>
          {Array.from({length: total}, (_item, i) => i+1).filter(n => Math.abs(n-page) < 2).map(n =>
            <button key={n} aria-current={n === page ? "page" : undefined} onClick={() => filter("page", String(n))}>{n}</button>)}
          <button aria-label="Next page" disabled={page === total} onClick={() => filter("page", String(page+1))}><ChevronRight/></button>
        </div>
      </div>}
    </div>
  </>
}
