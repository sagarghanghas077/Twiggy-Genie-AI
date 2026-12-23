// Built into web/dist, which the API serves at / (one URL). In dev, /api goes to uvicorn.
export default {
  server: { proxy: { "/api": "http://localhost:8000" } },
};
