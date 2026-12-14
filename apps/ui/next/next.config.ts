import type { NextConfig } from "next";
import path from "node:path";

const developmentHost = process.env.WORKBENCH_DEV_HOST;

export default {
  // Flush proxied FastAPI events as they arrive.
  compress: false,
  allowedDevOrigins: ["127.0.0.1", "localhost", ...(developmentHost ? [developmentHost] : [])],
  agentRules: false,
  output: process.env.WORKBENCH_STANDALONE === "1" ? "standalone" : undefined,
  outputFileTracingRoot: path.resolve(__dirname, "../../.."),
  transpilePackages: ["@workbench/api-client", "@workbench/design-tokens"],
} satisfies NextConfig;
