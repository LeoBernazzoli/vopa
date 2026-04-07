import { apiClient } from './client.ts';

export async function getLocalPublicRuntimeBootstrap() {
  const response = await apiClient.get('/dev/bootstrap');
  return response.data;
}
