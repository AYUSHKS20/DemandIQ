import type { NextConfig } from "next";

const config: NextConfig = {
  // The repository root has no package.json, so pin the app folder explicitly.
  turbopack: { root: __dirname },
};

export default config;
