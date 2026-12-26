import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

function App() {
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    const controller = new AbortController();

    async function checkHealth() {
      try {
        const response = await fetch("/api/health", {
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok) {
          throw new Error("Health check failed");
        }

        const data = await response.json();
        setStatus(data.status === "ok" ? "online" : "error");
      } catch {
        if (!controller.signal.aborted) {
          setStatus("error");
        }
      }
    }

    checkHealth();
    return () => controller.abort();
  }, [attempt]);

  function retry() {
    setStatus("checking");
    setAttempt((current) => current + 1);
  }

  const message = {
    checking: "Checking the API…",
    online: "API connected",
    error: "Couldn’t reach the API",
  }[status];

  return (
    <main className="grid min-h-dvh place-items-center px-5 py-10">
      <section
        aria-labelledby="title"
        className="w-full max-w-lg rounded-[2rem] border border-violet-200 bg-white p-7 shadow-xl shadow-violet-950/5 sm:p-10"
      >
        <h1 id="title" className="text-4xl font-bold tracking-tight sm:text-5xl">
          Twiggy Genie
        </h1>
        <p className="mt-4 text-lg text-violet-950/80">Hello, world!</p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <p
            role="status"
            className={
              status === "online"
                ? "rounded-full bg-emerald-100 px-4 py-2 text-sm font-medium text-emerald-950"
                : "rounded-full bg-violet-100 px-4 py-2 text-sm font-medium text-violet-950"
            }
          >
            {message}
          </p>
          {status === "error" && (
            <button
              type="button"
              onClick={retry}
              className="rounded-full bg-violet-900 px-4 py-2 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-900"
            >
              Retry
            </button>
          )}
        </div>
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
