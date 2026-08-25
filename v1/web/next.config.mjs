/** @type {import('next').NextConfig} */
const nextConfig = {
  // standalone server reads v1/.env for ClickHouse credentials server-side
  serverExternalPackages: [],
};

export default nextConfig;
