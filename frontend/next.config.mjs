const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

/** @type {import("next").NextConfig} */
const nextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/health",
        destination: new URL("/health", backendUrl).href,
      },
    ];
  },
};

export default nextConfig;
