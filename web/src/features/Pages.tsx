import { useState } from "react"
import { Check, Mail, Minus, PencilLine } from "lucide-react"
import { Avatar, date, Role } from "../ui/common"
import type { PageProps } from "./Actions"

export function Invitations({ data, open }: PageProps) {
  if (!data.invitations.length) return <div className="empty"><Mail/><h3>No pending invitations</h3>
    <p>New invitations will appear here until accepted, revoked or expired.</p></div>
  return <>
    <p className="hint">Local delivery is on. Run <code>./dev inbox</code> from the project folder to read invitation codes.</p>
    <section className="box">
      {data.invitations.map(item => <div className="line" key={item.id}>
        <div className="row"><Avatar name={item.name}/><div className="person"><b>{item.name}</b><small>{item.email}</small></div></div>
        <Role role={item.role}/><span>Expires {date(item.expires_at, true)}</span>
        {data.assignable.includes(item.role) && <button onClick={() => open({type:"revoke", id:item.id, email:item.email})}>Revoke</button>}
      </div>)}
    </section>
  </>
}

const actions: Record<string, string> = {
  "members.read": "View active members", "activity.read": "Read activity log",
  "members.manage": "Manage member access", "invitations.manage": "Manage invitations",
  "admins.manage": "Appoint administrators", "organization.edit": "Edit organization",
  "ownership.transfer": "Transfer ownership",
}

export function Roles({ data }: PageProps) {
  return <div className="box scrollable"><table className="policies">
    <thead><tr><th>Permission</th>
      {Object.keys(data.roles).map(role => <th key={role}><Role role={role}/></th>)}
    </tr></thead>
    <tbody>{Object.entries(actions).map(([action, label]) => <tr key={action}><td>{label}</td>
      {Object.entries(data.roles).map(([role, rights]) => <td key={role}>
        {rights.includes(action) ? <Check aria-label="Granted" color="#087352"/> : <Minus aria-label="Denied" color="#adb7b1"/>}
      </td>)}
    </tr>)}</tbody>
  </table></div>
}

export function Activity({ data }: PageProps) {
  return <section className="box">
    {data.activity.map((item, i) => <div className="line" key={i}>
      <div className="row"><Avatar name={item.actor}/>
        <div className="person"><b>{item.action} · {item.subject}</b><small>{item.actor}</small></div></div>
      <time dateTime={item.created_at}>{date(item.created_at, true)}</time>
    </div>)}
  </section>
}

export function Organization({ data, open }: PageProps) {
  const [target, setTarget] = useState("")
  const eligible = data.members.filter(item => item.status === "active" && item.id !== data.current.id)
  const successor = eligible.find(item => item.id === target)
  return <>
    <section className="box">
      <div className="line">
        <div className="person"><b>Organization name</b><small>{data.name}</small></div>
        {data.permissions.includes("organization.edit") && <button onClick={() => open({type:"rename"})}><PencilLine/>Rename</button>}
      </div>
      <div className="line"><div className="person"><b>Owner</b><small>{data.members.find(item => item.role === "Owner")?.name}</small></div></div>
      <div className="line"><div className="person"><b>Your role</b><small>{data.current.role}</small></div></div>
    </section>
    {data.permissions.includes("ownership.transfer") && <section className="box transfer">
      <h2>Transfer ownership</h2><p>Choose an active member to replace you as owner. You will become an Admin.</p>
      {eligible.length > 0 ? <div className="row">
        <select aria-label="New owner" value={target} onChange={event => setTarget(event.target.value)}>
          <option value="">Select a member</option>
          {eligible.map(item => <option key={item.id} value={item.id}>{item.name} ({item.email})</option>)}
        </select>
        <button disabled={!successor} onClick={() => successor && open({type:"transfer", member:successor})}>Transfer ownership</button>
      </div> : <p>Invite another member to enable transfer.</p>}
    </section>}
  </>
}
