import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Trình duyệt chỉ thấy một origin (:5174). /api đi tới core, /ai đi tới dịch vụ AI.
// Nhờ vậy cookie session_token do core đặt khi đăng nhập dùng được cho cả /ai, và core không cần CORS.
const CORE = process.env.AI_WEB_CORE_URL || 'http://localhost:8765';
const AI = process.env.AI_WEB_AI_URL || 'http://localhost:8800';

export default defineConfig({
  plugins: [react()],
  server: { port: 5174, proxy: { '/api': CORE, '/ai': AI } },
  preview: { port: 4174, proxy: { '/api': CORE, '/ai': AI } },
});
