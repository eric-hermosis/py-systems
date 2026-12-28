import { useState, type FormEvent } from "react"
import { useMutation } from "@tanstack/react-query"
import { useNavigate } from "react-router-dom"
import { api, cache, type Member, type Workspace, type Change, type Invite } from "../api/client"
import { Dialog } from "../ui/common"

export type Action =
  | { type: Change["action"]; member: Member }
  | { type: "invite" | "rename" }
  | { type: "revoke"; id: string; email: string }

export type PageProps = { data: Workspace; open: (action: Action) => void }

export function Join() {
  const navigate = useNavigate()
  const join = useMutation({
    mutationFn: async (code: string) => {
      const { data } = await api.POST("/api/invitations/accept", { body: { code } })
      return data!
    },
    onSuccess: async id => {
      await cache.invalidateQueries({ queryKey: ["organizations"] })
      navigate(`/${id}/members`)
    },
  })
  return <form onSubmit={event => {
    event.preventDefault()
    join.mutate(String(new FormData(event.currentTarget).get("code")).trim())
  }}>
    <label>Invitation code<input name="code" autoComplete="off" required maxLength={128}/></label>
    {join.error && <p role="alert">{join.error.message}</p>}
    <button className="primary" disabled={join.isPending}>Join organization</button>
  </form>
}

const titles = {
  invite: "Invite member", revoke: "Revoke invitation", rename: "Rename organization",
  remove: "Remove access", role: "Change role", transfer: "Transfer ownership",
  suspend: "Suspend access", restore: "Restore access",
}

export function Actions({ data, action, id, close, done }: {
  data: Workspace; action: Action; id: string; close: () => void; done: (message: string) => void
}) {
  const member = "member" in action ? action.member : undefined
  const [role, setRole] = useState(member?.role ?? "Member")
  const mutation = useMutation({
    mutationFn: async (values: FormData) => {
      const params = { path: { id } }
      const name = String(values.get("name")).trim()
      if (action.type === "invite") {
        const body = { name, email: String(values.get("email")).trim(), role, days: Number(values.get("days")) as Invite["days"] }
        await api.POST("/api/organizations/{id}/invitations", { params, body })
        return "Invitation saved. Run ./dev inbox to read the code."
      }
      if (action.type === "revoke") {
        await api.DELETE("/api/organizations/{id}/invitations/{invitation_id}", {
          params: { path: { id, invitation_id: action.id } },
        })
        return "Invitation revoked."
      }
      if ("member" in action) {
        await api.POST("/api/organizations/{id}/members/{member_id}", {
          params: { path: { id, member_id: action.member.id } },
          body: { action: action.type, role: action.type === "role" ? role : undefined },
        })
        return "Member access updated."
      }
      await api.POST("/api/organizations/{id}", { params, body: { name } })
      return "Organization renamed."
    },
    onSuccess: async message => {
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["workspace", id] }),
        cache.invalidateQueries({ queryKey: ["organizations"] }),
      ])
      done(message)
    },
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    mutation.mutate(new FormData(event.currentTarget))
  }
  const title = titles[action.type]
  const destructive = ["remove", "revoke", "suspend", "transfer"].includes(action.type)
  return <Dialog title={title} close={() => { if (!mutation.isPending) close() }}>
    <form onSubmit={submit}>
      {action.type === "invite" && <>
        <p>Invite someone to {data.name}. Their code will appear in the local mailbox, accessible with <code>./dev inbox</code>.</p>
        <label>Full name<input name="name" autoFocus required maxLength={80} placeholder="Alex Morgan"/></label>
        <label>Email address<input name="email" type="email" required maxLength={254} placeholder="alex@example.com"/></label>
      </>}
      {action.type === "rename" && <label>Organization name<input name="name" defaultValue={data.name} required maxLength={80}/></label>}
      {action.type === "revoke" && <p>The invitation code for <b>{action.email}</b> will stop working.</p>}
      {member && <p><b>{member.name}</b> ({member.email})</p>}
      {action.type === "remove" && <p>This member will lose access to {data.name}. They will need a new invitation to rejoin. Their history will be preserved.</p>}
      {action.type === "transfer" && <p>This member will become the sole owner of {data.name}. Your role will change to Admin. Only the new owner can transfer it back.</p>}
      {action.type === "suspend" && <p>Access to {data.name} will stop at the next request. You can restore it later.</p>}
      {action.type === "restore" && <p>This member will regain their {member?.role} permissions in {data.name}.</p>}
      {(action.type === "role" || action.type === "invite") &&
        <label>Role<select value={role} onChange={event => setRole(event.target.value)}>
          {data.assignable.map(item => <option key={item}>{item}</option>)}
        </select></label>}
      {action.type === "invite" && <label>Invitation expires in<select name="days" defaultValue="7">
        {[1,7,14,30].map(days => <option key={days} value={days}>{days} day{days > 1 && "s"}</option>)}
      </select></label>}
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      <div className="row end">
        <button type="button" disabled={mutation.isPending} onClick={close}>Cancel</button>
        <button className={destructive ? "danger" : "primary"}
          disabled={mutation.isPending || (action.type === "role" && role === member?.role)}>
          {mutation.isPending ? "Saving…" : action.type === "invite" ? "Create invitation" : title}
        </button>
      </div>
    </form>
  </Dialog>
}
