import { defineConfig } from 'vite';
import { resolve } from 'path';

export default defineConfig({
  build: {
    emptyOutDir: false,
    outDir: resolve(import.meta.dirname, 'public'),
    lib: {
      entry: resolve(import.meta.dirname, 'src/interceptor/index.ts'),
      name: 'PrivaPromptInterceptor',
      formats: ['iife'],
      fileName: () => 'request-interceptor.js',
    },
    minify: true,
    sourcemap: false,
    rollupOptions: {
      output: {
        inlineDynamicImports: true,
      },
    },
  },
});
