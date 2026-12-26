// Built into web/dist, which the API serves at / (one URL). In dev, /api goes to uvicorn.
// `npm test` runs the component tests in jsdom (no browser needed).
export default {
  server: { proxy: { "/api": "http://localhost:8000" } },
  test: { environment: "jsdom" },
};
