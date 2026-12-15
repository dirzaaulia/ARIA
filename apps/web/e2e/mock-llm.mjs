// Minimal OpenAI-compatible server so the E2E run never calls a real provider.
import { createServer } from "node:http";

const REPLY = "E2E-PONG from the local mock model.";
const PORT = Number(process.env.MOCK_LLM_PORT ?? 8799);

createServer((req, res) => {
  let body = "";
  req.on("data", (chunk) => (body += chunk));
  req.on("end", () => {
    if (req.method !== "POST") {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ data: [{ id: "mock-model" }] }));
      return;
    }
    if (JSON.parse(body || "{}").stream) {
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      res.write(`data: ${JSON.stringify({ choices: [{ delta: { content: REPLY } }] })}\n\n`);
      res.end("data: [DONE]\n\n");
      return;
    }
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ choices: [{ message: { content: REPLY } }], usage: {} }));
  });
}).listen(PORT, "127.0.0.1");
