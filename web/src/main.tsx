import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import "./styles/tokens.css"
import { App } from "./App"
import "./board/skin.css" // after every screen's own styles: the shared board atoms win at equal specificity
import { applyTheme, savedTheme } from "./shell/theme"

applyTheme(savedTheme())
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>)
