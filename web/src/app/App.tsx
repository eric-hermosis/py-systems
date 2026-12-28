import { useEffect, useState } from "react"
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import {
  ArrowUpRight, BookOpen, Building2, Check, ChevronRight, ChevronsUpDown,
  CircleHelp, History, Mail, PanelLeft, Plus, Settings2, ShieldCheck, Users, X,
} from "lucide-react"
import { cache, organizations, startSession, workspace, type Summary, type Workspace } from "../api/client"
import { Avatar, Dialog, Notice } from "../ui/common"
import { Brand, Landscape } from "./Hermosys"
import { Directory } from "../features/Directory"
import { Activity, Invitations, Organization, Roles } from "../features/Pages"
import { Actions, Join, type Action } from "../features/Actions"
import styles from "./App.module.css"

const pages = [
  { path: "members", title: "Members", icon: Users, permission: "members.read" },
  { path: "invitations", title: "Invitations", icon: Mail, permission: "invitations.manage" },
  { path: "roles", title: "Roles & permissions", icon: ShieldCheck, permission: "members.read" },
  { path: "activity", title: "Activity log", icon: History, permission: "activity.read" },
  { path: "settings", title: "Organization", icon: Settings2, permission: "members.read" },
]

export function App() {
  const session = useQuery({ queryKey: ["account"], queryFn: startSession, staleTime: Infinity })
  const list = useQuery({ queryKey: ["organizations"], queryFn: organizations, enabled: !!session.data })
  const error = session.error || list.error
  if (error) return <Notice error={error}/>
  if (!list.data) return <div className="centered" role="status">Opening workspace…</div>
  const first = list.data[0]
  return <Routes>
    <Route path="/:id/:page" element={<WorkspacePage choices={list.data}/>}/>
    <Route path="*" element={first ? <Navigate replace to={`/${first.id}/members`}/> : <Welcome/>}/>
  </Routes>
}

function Welcome() {
  return <main className="centered">
    <Brand/>
    <h1>Join an organization</h1>
    <p>This account has no active memberships. Enter a code from your invitation to get started.</p>
    <Join/>
    <a href="/account">Manage account</a>
  </main>
}

function WorkspacePage({ choices }: { choices: Summary[] }) {
  const { id = "", page } = useParams()
  const query = useQuery({ queryKey: ["workspace", id], queryFn: () => workspace(id) })
  // Re-read on navigation so another browser's accepted invitation is visible.
  const refetch = query.refetch
  useEffect(() => { void refetch() }, [page, refetch])
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible") {
        void cache.invalidateQueries({ queryKey: ["workspace", id] })
        void cache.invalidateQueries({ queryKey: ["organizations"] })
      }
    }
    document.addEventListener("visibilitychange", refresh)
    return () => document.removeEventListener("visibilitychange", refresh)
  }, [id])
  if (query.error) return <Notice error={query.error}/>
  if (!query.data) return <div className="centered" role="status">Loading organization…</div>
  return <Shell key={id} data={query.data} id={id} page={page!} choices={choices}/>
}

function Shell({ data, id, page, choices }: {
  data: Workspace; id: string; page: string; choices: Summary[]
}) {
  const [action, setAction] = useState<Action>()
  const [panel, setPanel] = useState<"switch" | "join" | "guide">()
  const [mobile, setMobile] = useState(false)
  const [collapsed, setCollapsed] = useState(false)
  const [message, setMessage] = useState("")
  const navigate = useNavigate()
  const location = useLocation()
  useEffect(() => {
    setPanel(undefined)
    setMobile(false)
    setAction(undefined)
  }, [location.pathname])
  useEffect(() => {
    if (!message) return
    const timer = window.setTimeout(() => setMessage(""), 4800)
    return () => window.clearTimeout(timer)
  }, [message])
  const visible = pages.filter(item => data.permissions.includes(item.permission))
  const selected = visible.find(item => item.path === page)
  useEffect(() => { document.title = [selected?.title, data.name, "Hermosys"].join(" · ") }, [selected, data.name])
  if (!selected) return <Navigate replace to={`/${id}/members`}/>
  const canInvite = data.permissions.includes("invitations.manage")
  const close = () => setPanel(undefined)
  const props = { data, open: setAction }
  return <div className={[styles.layout, mobile && styles.mobile, collapsed && styles.collapsed].filter(Boolean).join(" ")}>
    {mobile && <button aria-label="Dismiss navigation" className={styles.backdrop} onClick={() => setMobile(false)}/>}
    <aside className={styles.sidebar}>
      <div className="row between"><Brand/>
        <button aria-label="Close navigation" className={styles.close} onClick={() => setMobile(false)}><X/></button>
      </div>
      <button className={styles.org} onClick={() => setPanel("switch")} aria-label="Switch organization">
        <Building2 size={18}/><span>{data.name}</span><ChevronsUpDown size={16}/>
      </button>
      <nav aria-label="Administration">
        <div className={styles.label}>Administration</div>
        {visible.map(({path, icon: Icon, title}) =>
          <NavLink key={path} to={`/${id}/${path}`} className={({isActive}) => isActive ? styles.active : ""}>
            <Icon/>{title}
            {path === "invitations" && data.invitations.length > 0 && <span className="count">{data.invitations.length}</span>}
          </NavLink>)}
      </nav>
      <Landscape/>
      <a href="/account" className={styles.profile} title="Manage account">
        <Avatar name={data.current.name}/><div className="person"><b>{data.current.name}</b><small>{data.current.role}</small></div>
        <ArrowUpRight size={17}/>
      </a>
    </aside>
    <div className={styles.body}>
      <header className={styles.top}>
        <button className="ghost square" aria-label="Toggle navigation" onClick={() => {
          if (window.matchMedia("(max-width: 850px)").matches) setMobile(!mobile)
          else setCollapsed(!collapsed)
        }}><PanelLeft size={18}/></button>
        <span className={styles.divider}/>
        <span className={styles.crumb}>Administration</span><ChevronRight className={styles.crumb} size={15}/>
        <strong>{selected.title}</strong>
        <button className="ghost" aria-label="Quick guide" onClick={() => setPanel("guide")}><CircleHelp size={17}/><span>Quick guide</span></button>
      </header>
      <main className={styles.content}>
        <div className={styles.heading}>
          <div><h1>{selected.title}</h1>
            <p>{({
              members: "Manage your team members and their access.",
              invitations: "Track pending invitations and revoke unused codes.",
              roles: "See what each role can do in this organization.",
              activity: "Review the latest 100 changes in this organization.",
              settings: "Manage your organization name and ownership.",
            } as Record<string, string>)[page]}</p>
          </div>
          {canInvite && ["members", "invitations"].includes(page) &&
            <button className="primary" onClick={() => setAction({type:"invite"})}><Plus/>Invite member</button>}
        </div>
        {page === "members" && <Directory {...props}/>}
        {page === "invitations" && <Invitations {...props}/>}
        {page === "roles" && <Roles {...props}/>}
        {page === "activity" && <Activity {...props}/>}
        {page === "settings" && <Organization {...props}/>}
      </main>
    </div>
    {panel === "switch" && <Dialog title="Switch organization" close={close}>
      {choices.map(choice => <Link key={choice.id} className="choice" to={`/${choice.id}/members`} onClick={close}>
        <Building2/>{choice.name}{choice.id === id && <Check/>}</Link>)}
      <button className="choice" onClick={() => setPanel("join")}><Plus/>Join with a code</button>
    </Dialog>}
    {panel === "join" && <Dialog title="Join an organization" close={close}><Join/></Dialog>}
    {panel === "guide" && <Dialog title="Quick guide" close={close}>
      <div className="guide">
        <h3><BookOpen/> Try the local demo</h3>
        <p>Use the menu on a member’s row to manage access. Check the activity log after a change.</p>
        <h3>Invite someone</h3>
        <p>Invite a fictional email. Run <code>./dev inbox</code> in the project folder to read the local message. No email leaves your machine.</p>
        <h3>Join as a new member</h3>
        <p>In a private browser window, create an account, sign in and open the workspace. Paste the invitation code there.</p>
        <button onClick={() => setPanel("join")}>Join with a code</button>
      </div>
    </Dialog>}
    {action && <Actions data={data} action={action} id={id} close={() => setAction(undefined)}
      done={text => {
        if (action.type === "invite") navigate(`/${id}/invitations`)
        setAction(undefined)
        setMessage(text)
      }}/>}
    {message && <div className="toast" role="status"><Check/>{message}<button aria-label="Dismiss message" onClick={() => setMessage("")}><X/></button></div>}
  </div>
}
