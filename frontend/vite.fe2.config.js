import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const backendPort = Number(process.env.FE2_BACKEND_PORT || 8766);
// Dịch vụ AI (Stage 2). Cùng origin với /api để dùng chung cookie phiên của core.
const aiPort = Number(process.env.FE2_AI_PORT || 8800);

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5174,
    strictPort: true,
    proxy: { '/api': `http://127.0.0.1:${backendPort}`, '/ai': `http://127.0.0.1:${aiPort}` },
  },
  preview: { port: 4174 },
});
