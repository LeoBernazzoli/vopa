import { apiClient } from './client.ts';

export interface ProjectResponse {
  id: string;
  title: string;
  description: string | null;
  cover_image_url: string | null;
  document_count: number;
  material_count: number;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionResponse {
  id: string;
  project_id: string;
  session_type: string;
  config_status: string | null;
  material_id: string | null;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export async function listProjects(): Promise<ProjectResponse[]> {
  const { data } = await apiClient.get('/projects');
  return data;
}

export async function createProject(title: string, description?: string): Promise<ProjectResponse> {
  const { data } = await apiClient.post('/projects', { title, description });
  return data;
}

export async function getProject(id: string): Promise<ProjectResponse> {
  const { data } = await apiClient.get(`/projects/${id}`);
  return data;
}

export async function getProjectDocuments(projectId: string) {
  const { data } = await apiClient.get(`/projects/${projectId}/documents`);
  return data;
}

export async function getProjectChatSessions(
  projectId: string,
  sessionType?: string,
): Promise<ChatSessionResponse[]> {
  const params = sessionType ? { session_type: sessionType } : {};
  const { data } = await apiClient.get(`/projects/${projectId}/chat/sessions`, { params });
  return data;
}

export async function updateProject(
  id: string,
  updates: { title?: string; description?: string; cover_image_url?: string },
): Promise<ProjectResponse> {
  const { data } = await apiClient.put(`/projects/${id}`, updates);
  return data;
}

export async function createChatSession(
  projectId: string,
  sessionType: string = 'configuration',
): Promise<ChatSessionResponse> {
  const { data } = await apiClient.post(`/projects/${projectId}/chat/sessions`, {
    session_type: sessionType,
  });
  return data;
}
