/**
 * Course content types — mirrors Python dataclasses from vopa.v14.models.
 */

export const BeatType = {
  HOOK: 'hook',
  TEACH: 'teach',
  EXAMPLE: 'example',
  CHECK: 'check',
  PRACTICE: 'practice',
  RECAP: 'recap',
  BRIDGE: 'bridge',
} as const;

export type BeatType = (typeof BeatType)[keyof typeof BeatType];

export const BloomLevel = {
  REMEMBER: 'remember',
  UNDERSTAND: 'understand',
  APPLY: 'apply',
  ANALYZE: 'analyze',
  EVALUATE: 'evaluate',
  CREATE: 'create',
} as const;

export type BloomLevel = (typeof BloomLevel)[keyof typeof BloomLevel];

export interface ContentPoint {
  text: string;
  source_chunk_id?: string;
  confidence?: number;
}

export interface VisualAssetRef {
  id?: string;
  document_image_asset_id: string;
  image_id?: string;
  source_document_id?: string;
  page?: number;
  caption?: string;
  alt_text?: string;
  selection_mode?: 'auto' | 'manual';
  analysis_confidence?: number;
  source_heading?: string;
}

export interface BeatVisualAssetWarning {
  type: string;
  module_id: string;
  old_beat_id: string;
  reason: string;
  dropped_asset_document_image_asset_id?: string;
}

export interface Beat {
  id: string;
  beat_type: BeatType;
  title: string;
  entity_ids: string[];
  entity_names: string[];
  duration_seconds: number;
  bloom_level: BloomLevel;
  content_points: ContentPoint[];
  visual_asset_state?: 'auto_eligible' | 'manual_selected' | 'manual_suppressed';
  visual_assets: VisualAssetRef[];
  verification_prompt?: string;
  practice_scenario?: string;
  check_question?: string;
  recap_content?: string;
}

export interface CourseModule {
  module_id: string;
  title: string;
  description: string;
  sequence_number: number;
  bloom_level: BloomLevel;
  beats: Beat[];
  duration_seconds: number;
  entity_names: string[];
}

export interface CoursePackage {
  course_id: string;
  title: string;
  description: string;
  modules: CourseModule[];
  total_duration_seconds: number;
  bloom_distribution: Record<string, number>;
  metadata?: Record<string, unknown>;
  visual_asset_warnings?: BeatVisualAssetWarning[];
}
