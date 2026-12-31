import { createApp } from 'vue';
import '@/assets/css/main.css';
import PopupApp from '@/components/popup/PopupApp.vue';
import { i18n } from '@/locales';

createApp(PopupApp).use(i18n).mount('#app');
