import { useEffect, useRef, type ReactNode } from "react"
import { Crown, ShieldCheck, UserRound, Eye, X } from "lucide-react"

export function Avatar({ name }: { name: string }) {
  const initials = name.split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase()
  const index = (name.charCodeAt(0) + name.length) % 8
  return <span aria-hidden="true" className={"avatar tint" + index}>{initials}</span>
}

export function Role({ role }: { role: string }) {
  const Icon = role === "Owner" ? Crown : role === "Admin" ? ShieldCheck : role === "Auditor" ? Eye : UserRound
  return <span className="role"><Icon size={16}/>{role}</span>
}

export function date(value: string, time = false) {
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium", timeStyle: time ? "short" : undefined,
  }).format(new Date(value))
}

export function Dialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} onCancel={close} aria-labelledby="dialog-title"
    onClick={event => { if (event.target === ref.current) close() }}>
    <section className="dialog-content">
      <div className="row between">
        <h2 id="dialog-title">{title}</h2>
        <button className="ghost square" aria-label="Close" onClick={close}><X/></button>
      </div>
      {children}
    </section>
  </dialog>
}

export function Notice({ error }: { error: Error }) {
  return <div className="centered">
    <h2>Workspace unavailable</h2><p role="alert">{error.message}</p>
    <div className="row"><a className="button" href="/account">Account</a>
    <button className="primary" onClick={() => window.location.assign("/app")}>Open workspace</button></div>
  </div>
}
