import { getApiBaseUrl } from './base.ts';
import { apiClient } from './client.ts';

export interface MaterialResponse {
  id: string;
  project_id: string;
  material_type: string;
  title: string;
  description: string | null;
  config: Record<string, unknown>;
  status: string;
  error_message: string | null;
  module_count: number;
  total_duration_minutes: number | null;
  created_at: string;
  updated_at: string;
}

export interface ModuleResponse {
  id: string;
  material_id: string;
  order_index: number;
  title: string;
  canonical_module_id?: string | null;
  base_notes_md: string | null;
  base_speaker_notes_md: string | null;
  content_md: string | null;
  content_html: string | null;
  content_json: Record<string, unknown> | null;
  notes_md: string | null;
  speaker_notes_md: string | null;
  assessment: Record<string, unknown> | null;
  duration_minutes: number | null;
  bloom_level: string | null;
  is_manually_edited: boolean;
  created_at: string;
  updated_at: string;
}

export interface CourseEditResponse {
  operation: string;
  params: Record<string, unknown>;
  package_id: string;
  canonical_state_version: number;
  generation_engine: string;
  review_state: Record<string, unknown> | null;
}

export interface MaterialCanonicalStateResponse {
  id: string;
  material_id: string;
  ckb_id: string;
  package_id: string;
  blueprint_id: string;
  package_version: number;
  generation_engine: string;
  review_state: Record<string, unknown> | null;
  course_config_json: Record<string, unknown>;
  blueprint_json: Record<string, unknown>;
  package_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface BeatImageCandidateResponse {
  module_idx: number;
  module_id: string;
  beat: {
    id: string;
    type: string;
    topic: string;
    visual_asset_state: 'auto_eligible' | 'manual_selected' | 'manual_suppressed';
    current_document_image_asset_id?: string | null;
  };
  candidates: Array<{
    document_image_asset_id: string;
    image_id?: string | null;
    source_document_id?: string | null;
    page?: number | null;
    caption?: string | null;
    alt_text?: string | null;
    analysis_confidence?: number | null;
    source_heading?: string | null;
    selected: boolean;
    content_url?: string | null;
  }>;
  visual_asset_warnings: Array<{
    type: string;
    module_id: string;
    old_beat_id: string;
    reason: string;
    dropped_asset_document_image_asset_id?: string | null;
  }>;
}

export interface ModuleProjectionResponse {
  module_id: string;
  material_id: string;
  canonical_module_id: string | null;
  title: string;
  base_content_json: Record<string, unknown>;
  base_notes_md: string | null;
  base_speaker_notes_md: string | null;
  overlay_ops_json: Array<Record<string, unknown>>;
  resolved_content_json: Record<string, unknown>;
  resolved_content_html: string;
  resolved_content_md: string;
  resolved_notes_md: string | null;
  resolved_speaker_notes_md: string | null;
  projection_version: number;
  has_overlays: boolean;
  is_manually_edited: boolean;
}

export interface CanonicalModuleUpdatePayload {
  title?: string;
  content_md?: string;
  content_html?: string;
  content_json?: Record<string, unknown>;
  notes_md?: string;
  speaker_notes_md?: string;
}

export interface ManualDirtyModuleUpdatePayload {
  assessment?: Record<string, unknown>;
}

export type RegenerationScope =
  | 'full_module'
  | 'intro'
  | 'objectives'
  | 'beats_subset'
  | 'assessment_context';

export type RewriteMode =
  | 'refine'
  | 'expand'
  | 'compress'
  | 'reframe'
  | 'simplify'
  | 'deepen';

export type PreserveField =
  | 'title'
  | 'objectives'
  | 'assessment'
  | 'notes'
  | 'speaker_notes';

export type RetrievalScope =
  | 'module_only'
  | 'module_plus_neighbors'
  | 'project_context';

export interface RegenerateModuleRequest {
  instructions: string;
  regeneration_scope?: RegenerationScope;
  target_beat_indices?: number[];
  rewrite_mode?: RewriteMode;
  preserve?: PreserveField[];
  target_bloom_level?: 'remember' | 'understand' | 'apply' | 'analyze' | 'evaluate' | 'create';
  retrieval_scope?: RetrievalScope;
  reason?: string;
}

export interface RegenerateModuleAcceptedResponse extends RegenerateModuleRequest {
  job_id: string;
  module_id: string;
  regeneration_scope: RegenerationScope;
  rewrite_mode: RewriteMode;
  preserve: PreserveField[];
  retrieval_scope: RetrievalScope;
}

export async function getMaterial(materialId: string): Promise<MaterialResponse> {
  const { data } = await apiClient.get(`/materials/${materialId}`);
  return data;
}

export async function getMaterialCanonicalState(
  materialId: string,
): Promise<MaterialCanonicalStateResponse> {
  const { data } = await apiClient.get(`/materials/${materialId}/canonical-state`);
  return data;
}

export async function getMaterialModules(materialId: string): Promise<ModuleResponse[]> {
  const { data } = await apiClient.get(`/materials/${materialId}/modules`);
  return data;
}

export async function getModule(materialId: string, moduleId: string): Promise<ModuleResponse> {
  const { data } = await apiClient.get(`/materials/${materialId}/modules/${moduleId}`);
  return data;
}

export async function getMaterialStructure(materialId: string) {
  const { data } = await apiClient.get(`/materials/${materialId}/structure`);
  return data;
}

export async function approveMaterialStructure(materialId: string) {
  const { data } = await apiClient.post(`/materials/${materialId}/structure/approve`);
  return data;
}

export async function modifyStructureManualDirty(
  materialId: string,
  body: { modules: Array<Record<string, unknown>> },
) {
  const { data } = await apiClient.post(`/materials/${materialId}/structure/modify`, body);
  return data;
}

export async function createModuleManualDirty(
  materialId: string,
  body: { title: string; content_md?: string | null },
): Promise<ModuleResponse> {
  const { data } = await apiClient.post(`/materials/${materialId}/modules`, body);
  return data;
}

export async function updateModule(
  materialId: string,
  moduleId: string,
  updates: CanonicalModuleUpdatePayload,
): Promise<ModuleResponse> {
  const { data } = await apiClient.put(`/materials/${materialId}/modules/${moduleId}`, updates);
  return data;
}

export async function updateModuleAssessmentManualDirty(
  materialId: string,
  moduleId: string,
  updates: ManualDirtyModuleUpdatePayload,
): Promise<ModuleResponse> {
  const { data } = await apiClient.put(`/materials/${materialId}/modules/${moduleId}`, updates);
  return data;
}

export async function splitModule(
  materialId: string,
  moduleId: string,
  body: { split_after_beat_idx: number; reason?: string },
): Promise<CourseEditResponse> {
  const { data } = await apiClient.post(`/materials/${materialId}/modules/${moduleId}/split`, body);
  return data;
}

export async function renameModule(
  materialId: string,
  moduleId: string,
  body: { title: string; reason?: string },
): Promise<CourseEditResponse> {
  const { data } = await apiClient.put(`/materials/${materialId}/modules/${moduleId}/title`, body);
  return data;
}

export async function updateModuleNotes(
  materialId: string,
  moduleId: string,
  body: { notes_md?: string | null; reason?: string },
): Promise<ModuleProjectionResponse> {
  const { data } = await apiClient.put(`/materials/${materialId}/modules/${moduleId}/notes`, body);
  return data;
}

export async function updateModuleSpeakerNotes(
  materialId: string,
  moduleId: string,
  body: { speaker_notes_md?: string | null; reason?: string },
): Promise<ModuleProjectionResponse> {
  const { data } = await apiClient.put(`/materials/${materialId}/modules/${moduleId}/speaker-notes`, body);
  return data;
}

export async function mergeModules(
  materialId: string,
  body: { module_ids: string[]; reason?: string },
): Promise<CourseEditResponse> {
  const { data } = await apiClient.post(`/materials/${materialId}/modules/merge`, body);
  return data;
}

export async function setModuleBloomTarget(
  materialId: string,
  moduleId: string,
  body: { bloom_level: 'remember' | 'understand' | 'apply' | 'analyze' | 'evaluate' | 'create'; reason?: string },
): Promise<CourseEditResponse> {
  const { data } = await apiClient.put(`/materials/${materialId}/modules/${moduleId}/bloom-target`, body);
  return data;
}

export async function getBeatImageCandidates(
  materialId: string,
  beatId: string,
): Promise<BeatImageCandidateResponse> {
  const { data } = await apiClient.get(`/materials/${materialId}/beats/${beatId}/image-candidates`);
  return data;
}

export async function replaceBeatVisualAsset(
  materialId: string,
  beatId: string,
  body: { document_image_asset_id: string; caption?: string | null; alt_text?: string | null; reason?: string },
): Promise<CourseEditResponse> {
  const { data } = await apiClient.put(`/materials/${materialId}/beats/${beatId}/visual-asset`, body);
  return data;
}

export async function suppressBeatVisualAsset(
  materialId: string,
  beatId: string,
): Promise<CourseEditResponse> {
  const { data } = await apiClient.delete(`/materials/${materialId}/beats/${beatId}/visual-asset`);
  return data;
}

export async function enableAutoBeatVisualAsset(
  materialId: string,
  beatId: string,
): Promise<CourseEditResponse> {
  const { data } = await apiClient.post(`/materials/${materialId}/beats/${beatId}/visual-asset/auto`);
  return data;
}

export function getMaterialImageAssetContentUrl(
  materialId: string,
  documentImageAssetId: string,
): string {
  const apiBase = getApiBaseUrl();
  return `${apiBase}/api/v1/materials/${materialId}/image-assets/${documentImageAssetId}/content`;
}

export async function deleteModuleManualDirty(
  materialId: string,
  moduleId: string,
): Promise<void> {
  await apiClient.delete(`/materials/${materialId}/modules/${moduleId}`);
}

export async function reorderModulesManualDirty(
  materialId: string,
  body: { order: string[] },
): Promise<void> {
  await apiClient.patch(`/materials/${materialId}/modules/reorder`, body);
}

export async function regenerateModule(
  materialId: string,
  moduleId: string,
  body: RegenerateModuleRequest,
): Promise<RegenerateModuleAcceptedResponse> {
  const { data } = await apiClient.post(`/materials/${materialId}/modules/${moduleId}/regenerate`, body);
  return data;
}

export async function regenerateSection(
  materialId: string,
  moduleId: string,
  body: { section_markdown: string; instructions: string; context_before?: string; context_after?: string; section_html?: string },
): Promise<{ new_section_markdown: string; new_section_html?: string }> {
  const { data } = await apiClient.post(`/materials/${materialId}/modules/${moduleId}/regenerate-section`, body);
  return data;
}

export async function restoreModuleVersion(
  materialId: string,
  moduleId: string,
  body: { version_number: number },
) {
  const { data } = await apiClient.post(`/materials/${materialId}/modules/${moduleId}/restore`, body);
  return data;
}

export async function exportMaterial(materialId: string, format: string) {
  const { data } = await apiClient.post(`/materials/${materialId}/export`, { format });
  return data;
}

export async function getExportStatus(exportId: string) {
  const { data } = await apiClient.get(`/materials/exports/${exportId}`);
  return data;
}

export interface BrandSettings {
  logo_url?: string;
  accent_color?: string;
  org_name?: string;
  footer_text?: string;
}

export async function getBrand(materialId: string): Promise<BrandSettings> {
  const { data } = await apiClient.get(`/materials/${materialId}/brand`);
  return data;
}

export async function updateBrand(materialId: string, brand: BrandSettings): Promise<BrandSettings> {
  const { data } = await apiClient.put(`/materials/${materialId}/brand`, brand);
  return data;
}

export async function generateBlock(
  materialId: string,
  moduleId: string,
  body: { block_type: string; instructions: string; section_context?: string; document_summary?: string },
): Promise<{ block: Record<string, unknown> }> {
  const { data } = await apiClient.post(
    `/materials/${materialId}/modules/${moduleId}/generate-block`,
    body,
  );
  return data;
}
