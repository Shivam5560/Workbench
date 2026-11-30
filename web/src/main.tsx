import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import "./styles/tokens.css"
import { initToken } from "./api"
import { App } from "./App"
import { applyTheme, savedTheme } from "./shell/theme"

applyTheme(savedTheme())
initToken()
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>)
