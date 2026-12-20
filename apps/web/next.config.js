const path = require("node:path");
const projectRoot = path.resolve(__dirname, "../..");
const api = process.env.NEXT_PUBLIC_API_BASE_EXTERNAL || process.env.NEXT_PUBLIC_API_BASE ||
  process.env.LEORNIAN_API_URL || `http://127.0.0.1:${process.env.BACKEND_PORT || 8088}`;

/** @type {import('next').NextConfig} */
module.exports = {
  agentRules: false,
  onDemandEntries: { maxInactiveAge: 15 * 60 * 1000, pagesBufferLength: 10 },
  // Each development port, acceptance server and native build has its own caches.
  distDir: process.env.LEORNIAN_NEXT_DIST_DIR || ".next",
  typescript: { tsconfigPath: process.env.LEORNIAN_NEXT_TSCONFIG || "tsconfig.json" },
  env: {
    NEXT_PUBLIC_APP_VERSION: require("../../package.json").version,
    NEXT_PUBLIC_API_BASE: api,
    NEXT_PUBLIC_AUTH_ENABLED: "false",
  },
  output: process.env.LEORNIAN_NATIVE_BUILD ? "standalone" : undefined,
  outputFileTracingRoot: projectRoot,
  experimental: {
    staleTimes: { dynamic: 60 },
    proxyClientMaxBodySize: 210 * 1024 * 1024,
    proxyTimeout: 30 * 60 * 1000,
  },
  devIndicators: { position: "bottom-right" },
  transpilePackages: ["mermaid"],
  async redirects() {
    return [
      { source: "/", destination: "/programming/study", permanent: false },
      { source: "/learning", destination: "/programming/study", permanent: false },
      { source: "/learning/new", destination: "/programming/study#/c/new", permanent: false },
      { source: "/learning/mastery/:path*", destination: "/programming/study", permanent: false },
      { source: "/mastery/:path*", destination: "/programming/study", permanent: false },
      { source: "/notebook/:path*", destination: "/notebooks/:path*", permanent: true },
      ...["books", "reading", "watching"].map(surface => ({
        source: `/${surface}/:path*`, destination: `/learning/${surface}/:path*`, statusCode: 301,
      })),
    ];
  },
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  turbopack: {
    root: projectRoot,
    resolveAlias: { cytoscape: "cytoscape/dist/cytoscape.cjs.js" },
  },
  webpack(config) {
    config.module.rules.push({
      test: /locales[/\\]en[/\\]app\.json$/,
      type: "javascript/auto",
      use: path.resolve(__dirname, "scripts/compact-locale-loader.cjs"),
    });
    config.resolve.alias.cytoscape = path.resolve(__dirname, "node_modules/cytoscape/dist/cytoscape.cjs.js");
    return config;
  },
};
