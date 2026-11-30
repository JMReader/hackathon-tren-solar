// Feature flags for internal demo modules, off by default in v1.
// Set NEXT_PUBLIC_ENABLE_* to "true" at build time to expose them.
export const ENABLE_OFFERS = process.env.NEXT_PUBLIC_ENABLE_OFFERS === "true"
export const ENABLE_EMPLOYERS = process.env.NEXT_PUBLIC_ENABLE_EMPLOYERS === "true"
