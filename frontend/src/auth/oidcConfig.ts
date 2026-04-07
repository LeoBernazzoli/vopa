import { UserManager, WebStorageStateStore } from 'oidc-client-ts';

const AUTHORITY = import.meta.env.VITE_ZITADEL_AUTHORITY as string || 'https://auth.vopa.io';
const CLIENT_ID = import.meta.env.VITE_ZITADEL_CLIENT_ID as string || '';
const REDIRECT_URI = import.meta.env.VITE_ZITADEL_REDIRECT_URI as string || `${window.location.origin}/callback`;
const POST_LOGOUT_URI = import.meta.env.VITE_ZITADEL_POST_LOGOUT_URI as string || `${window.location.origin}/`;

export const userManager = new UserManager({
  authority: AUTHORITY,
  client_id: CLIENT_ID,
  redirect_uri: REDIRECT_URI,
  post_logout_redirect_uri: POST_LOGOUT_URI,
  response_type: 'code',
  scope: 'openid profile email offline_access',
  automaticSilentRenew: true,
  silent_redirect_uri: `${window.location.origin}/silent-renew.html`,
  userStore: new WebStorageStateStore({ store: sessionStorage }),
});
