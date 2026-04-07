/**
 * Normalize Python CoursePackage.to_dict() output into the TypeScript
 * CoursePackage shape expected by frontend components.
 *
 * Python field names differ from TypeScript interfaces:
 *   - CoursePackage: id→course_id, metadata.title→title, etc.
 *   - CourseModule: id→module_id, sequence_order→sequence_number,
 *       skeleton.beats→beats (flattened), estimated_duration_minutes→duration_seconds
 *   - Beat: type→beat_type, topic→title, estimated_duration_seconds→duration_seconds,
 *       entity_ids→entity_names, content_points[].point→text
 */

import type {
  CoursePackage,
  CourseModule,
  Beat,
  ContentPoint,
  VisualAssetRef,
  BeatVisualAssetWarning,
} from '../types/course.ts';

export function normalizeCoursePackage(raw: Record<string, unknown>): CoursePackage {
  // Quick check: if already normalized (has course_id + modules[0].beats as flat array)
  if (
    typeof raw.course_id === 'string' &&
    Array.isArray(raw.modules) &&
    (raw.modules as Record<string, unknown>[]).length > 0 &&
    Array.isArray((raw.modules as Record<string, unknown>[])[0]?.beats)
  ) {
    return raw as unknown as CoursePackage;
  }

  const metadata = (raw.metadata ?? {}) as Record<string, unknown>;
  const rawModules = (raw.modules ?? []) as Record<string, unknown>[];

  const normalizedModules: CourseModule[] = rawModules.map((mod) => normalizeModule(mod));

  // Compute bloom distribution from all beats
  const bloomDist: Record<string, number> = {};
  for (const m of normalizedModules) {
    for (const b of m.beats) {
      const bl = b.bloom_level ?? 'understand';
      bloomDist[bl] = (bloomDist[bl] ?? 0) + 1;
    }
  }

  const totalDurationSeconds =
    (raw.total_duration_seconds as number) ??
    ((metadata.estimated_duration_minutes as number) ?? 0) * 60;

  const courseOpening = (raw.course_opening ?? {}) as Record<string, unknown>;
  const generationMetadata = (raw.generation_metadata ?? {}) as Record<string, unknown>;

  return {
    course_id: (raw.course_id as string) ?? (raw.id as string) ?? '',
    title: (raw.title as string) ?? (metadata.title as string) ?? '',
    description:
      (raw.description as string) ??
      (courseOpening.course_overview as string) ??
      '',
    modules: normalizedModules,
    total_duration_seconds: totalDurationSeconds,
    bloom_distribution: (raw.bloom_distribution as Record<string, number>) ?? bloomDist,
    metadata: metadata,
    visual_asset_warnings: (generationMetadata.visual_asset_warnings as BeatVisualAssetWarning[]) ?? [],
  };
}

function normalizeModule(mod: Record<string, unknown>): CourseModule {
  // Flatten skeleton.beats or use beats directly
  const skeleton = (mod.skeleton ?? {}) as Record<string, unknown>;
  const rawBeats: Record<string, unknown>[] =
    (mod.beats as Record<string, unknown>[]) ??
    (skeleton.beats as Record<string, unknown>[]) ??
    [];

  const beats: Beat[] = rawBeats.map((b) => normalizeBeat(b));

  // Derive bloom_level from most common beat bloom
  const bloomCounts: Record<string, number> = {};
  for (const b of beats) {
    const bl = b.bloom_level ?? 'understand';
    bloomCounts[bl] = (bloomCounts[bl] ?? 0) + 1;
  }
  const derivedBloom =
    Object.entries(bloomCounts).sort((a, b) => b[1] - a[1])[0]?.[0] ?? 'understand';

  // Derive entity_names from teach beat topics (entity_ids are UUIDs, not useful for display)
  const entityNames: string[] =
    (mod.entity_names as string[]) ?? extractEntityNames(beats);

  // Derive description from objectives
  const objectives = (mod.objectives ?? []) as Record<string, unknown>[];
  const description =
    (mod.description as string) ??
    (objectives
      .map((o) => o.statement as string)
      .filter(Boolean)
      .slice(0, 2)
      .join('. ') || '');

  const durationSeconds =
    (mod.duration_seconds as number) ??
    ((mod.estimated_duration_minutes as number) ?? 0) * 60;

  return {
    module_id: (mod.module_id as string) ?? (mod.id as string) ?? '',
    title: (mod.title as string) ?? '',
    description,
    sequence_number:
      (mod.sequence_number as number) ?? (mod.sequence_order as number) ?? 0,
    bloom_level: ((mod.bloom_level as string) ?? derivedBloom) as Beat['bloom_level'],
    beats,
    duration_seconds: durationSeconds,
    entity_names: entityNames,
  };
}

function normalizeBeat(b: Record<string, unknown>): Beat {
  const rawContentPoints = (b.content_points ?? []) as Record<string, unknown>[];
  const rawVisualAssets = (b.visual_assets ?? []) as Record<string, unknown>[];
  const contentPoints: ContentPoint[] = rawContentPoints.map((cp) => ({
    text: (cp.text as string) ?? (cp.point as string) ?? '',
    source_chunk_id: (cp.source_chunk_id as string) ?? undefined,
    confidence: (cp.confidence as number) ?? undefined,
  }));
  const visualAssets: VisualAssetRef[] = rawVisualAssets
    .filter((asset) => typeof asset.document_image_asset_id === 'string' && asset.document_image_asset_id)
    .map((asset) => ({
      id: (asset.id as string) ?? undefined,
      document_image_asset_id: asset.document_image_asset_id as string,
      image_id: (asset.image_id as string) ?? undefined,
      source_document_id: (asset.source_document_id as string) ?? undefined,
      page: (asset.page as number) ?? undefined,
      caption: (asset.caption as string) ?? undefined,
      alt_text: (asset.alt_text as string) ?? undefined,
      selection_mode: ((asset.selection_mode as 'auto' | 'manual') ?? 'auto'),
      analysis_confidence: (asset.analysis_confidence as number) ?? undefined,
      source_heading: (asset.source_heading as string) ?? undefined,
    }));

  return {
    id: (b.id as string) ?? '',
    beat_type: ((b.beat_type as string) ?? (b.type as string) ?? 'teach') as Beat['beat_type'],
    title: (b.title as string) ?? (b.topic as string) ?? '',
    entity_ids: (b.entity_ids as string[]) ?? [],
    entity_names: (b.entity_names as string[]) ?? [],
    duration_seconds:
      (b.duration_seconds as number) ?? (b.estimated_duration_seconds as number) ?? 60,
    bloom_level: ((b.bloom_level as string) ?? 'understand') as Beat['bloom_level'],
    content_points: contentPoints,
    visual_asset_state: ((b.visual_asset_state as Beat['visual_asset_state']) ?? 'auto_eligible'),
    visual_assets: visualAssets,
    verification_prompt: (b.verification_prompt as string) ?? undefined,
    practice_scenario:
      (b.practice_scenario as string) ?? (b.scenario as string) ?? undefined,
    check_question:
      (b.check_question as string) ?? (b.question as string) ?? undefined,
    recap_content: (b.recap_content as string) ?? undefined,
  };
}

function extractEntityNames(beats: Beat[]): string[] {
  const topics = new Set<string>();
  for (const b of beats) {
    if (b.title && b.beat_type === 'teach') {
      topics.add(b.title);
    }
  }
  return Array.from(topics).slice(0, 8);
}
