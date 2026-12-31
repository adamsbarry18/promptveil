import { registerMessageRouter } from '@/background/message-router';
import { getPolicies } from '@/storage/policies';
import { getProviders } from '@/storage/providers';
import { getSettings } from '@/storage/settings';

export default defineBackground(() => {
  registerMessageRouter();

  browser.runtime.onInstalled.addListener(() => {
    void Promise.all([getSettings(), getPolicies(), getProviders()]);
  });
});
