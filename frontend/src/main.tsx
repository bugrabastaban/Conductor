import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "framer-motion";
import "./styles.css";
import { App } from "./App";

const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 1_000 } } });
const root = document.getElementById("root");
if (!root) throw new Error("Conductor root not found");
createRoot(root).render(
  <React.StrictMode>
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="user">
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </MotionConfig>
    </QueryClientProvider>
  </React.StrictMode>,
);
