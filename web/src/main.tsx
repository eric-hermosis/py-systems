import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"
import { QueryClientProvider } from "@tanstack/react-query"
import "@fontsource-variable/inter"
import { cache } from "./api/client"
import { App } from "./app/App"
import "./ui/base.css"

window.addEventListener("pageshow", event => {
  if (event.persisted) window.location.reload()
})

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter basename="/app"><App /></BrowserRouter>
  </QueryClientProvider>
)
