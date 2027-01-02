import { defineConfig } from 'wxt';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  modules: ['@wxt-dev/module-vue', '@wxt-dev/i18n/module'],
  srcDir: 'src',

  zip: {
    includeSources: [
      'src',
      'public',
      'package.json',
      'tsconfig.json',
      'wxt.config.ts',
      'vite.interceptor.config.ts',
      'README.md',
    ],
    excludeSources: [
      'public/shadow-dom.css',
      'public/request-interceptor.js',
      'public/request-interceptor.js.map',
    ],
  },

  vite: ({ mode }) => {
    const isDevelopment = mode === 'development';
    return {
      plugins: [tailwindcss()],
      build: {
        // Keep sourcemaps OFF in dev to avoid WXT + @vitejs/plugin-vue duplicate default export bug.
        // See https://github.com/wxt-dev/wxt/issues/270 and #538.
        sourcemap: !isDevelopment,
        minify: !isDevelopment,
      },
    };
  },

  manifest: ({ browser }) => {
    const isFirefox = browser === 'firefox';
    return {
      name: '__MSG_extName__',
      description: '__MSG_extDescription__',
      default_locale: 'en',
      permissions: ['storage', 'tabs', 'scripting', 'alarms'],
      host_permissions: ['https://*/*', 'http://localhost/*', 'http://127.0.0.1/*'],
      web_accessible_resources: [
        {
          resources: [
            'request-interceptor.js',
            'shadow-dom.css',
            'icon/16.png',
            'icon/32.png',
            'icon/48.png',
            'icon/64.png',
            'icon/128.png',
            'icon/logo.svg',
          ],
          matches: ['<all_urls>'],
        },
      ],
      ...(isFirefox && {
        browser_specific_settings: {
          gecko: {
            id: process.env.FIREFOX_GECKO_ID || 'privaprompt@privaprompt.dev',
            strict_min_version: '140.0',
            data_collection_permissions: {
              required: ['none'],
            },
          },
        },
      }),
    };
  },
});
