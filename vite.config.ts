import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
const apiTarget=process.env.KITCHLOOP_API_TARGET??'http://127.0.0.1:8000';
export default defineConfig({plugins:[react()],server:{proxy:{'/api':apiTarget}},test:{environment:'jsdom',setupFiles:'src/test/setup.ts',clearMocks:true}});
