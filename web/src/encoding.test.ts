import { expect, it } from "vitest"

// Vite reads ?raw files as UTF-8 and turns invalid bytes into U+FFFD, so one in the text means a bad file.
const sources = import.meta.glob("./**/*.{ts,tsx,css}", { query: "?raw", import: "default", eager: true }) as Record<string, string>

it("every file under web/src is valid UTF-8", () => {
  expect(Object.keys(sources).length).toBeGreaterThan(20)
  expect(Object.keys(sources).filter((f) => sources[f].includes("\uFFFD"))).toEqual([])
})
