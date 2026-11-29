const backendOrigin = process.env.BACKEND_ORIGIN || "http://127.0.0.1:8000";

/** @type {import("next").NextConfig} */
const config = {
  async rewrites() {
    return [
      { source: "/api/health", destination: `${backendOrigin}/health` },
      {
        source: "/api/v1/:path*",
        destination: `${backendOrigin}/api/v1/:path*`,
      },
    ];
  },
};

export default config;
