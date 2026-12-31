import { bootstrapMainWorldInterceptor } from '@/interceptor/RequestInterceptor';

export default defineContentScript({
  matches: ['<all_urls>'],
  runAt: 'document_start',
  world: 'MAIN',
  main() {
    bootstrapMainWorldInterceptor();
  },
});
