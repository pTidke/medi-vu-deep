import index from '@/public/data/places.json';

/**
 * Area search for the map.
 *
 * The index is [geo_id, label] pairs, already sorted worst-served first by the
 * exporter. That ordering is the tiebreak: a search for "Los Angeles" matches
 * dozens of ZCTAs, and the useful one to offer first is the one the map exists
 * to talk about, not the lowest ZIP code.
 *
 * No fuzzy matching. Everything here is a real place name or a five-digit code,
 * and a typo-tolerant matcher on 1,395 short strings mostly produces confident
 * wrong answers — "Colma" for "Coloma" is a different town 150km away. Prefix
 * and word-boundary matching finds what people actually type and stays silent
 * otherwise, which is the better failure.
 */

export interface Area { id: string; label: string }

const AREAS: Area[] = (index.areas as [string, string][])
  .map(([id, label]) => ({ id, label }));

/** Lowercased once at module load rather than per keystroke per row. */
const HAYSTACK = AREAS.map((a) => a.label.toLowerCase());

export const AREA_COUNT = AREAS.length;

/**
 * Rank a match so the best one is offered first.
 *
 * Lower is better:
 *   0  exact ZIP
 *   1  label starts with the query          "need" -> Needles
 *   2  a word inside the label starts with it  "kern" -> Lake Isabella, Kern County
 *   3  ZIP starts with the query            "962"  -> 96201...
 *   4  appears anywhere
 */
function score(label: string, id: string, q: string): number {
  if (id === q) return 0;
  if (label.startsWith(q)) return 1;
  // Word boundary: after a space, comma or hyphen. Catches the county half of
  // "Lake Isabella, Kern County" and the second word of "Big River".
  if (new RegExp(`(^|[\\s,\\-])${escapeRe(q)}`).test(label)) return 2;
  if (id.startsWith(q)) return 3;
  if (label.includes(q)) return 4;
  return -1;
}

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function searchAreas(query: string, limit = 8): Area[] {
  const q = query.trim().toLowerCase();
  if (q.length < 2) return [];

  const hits: { area: Area; rank: number; i: number }[] = [];
  for (let i = 0; i < AREAS.length; i++) {
    const rank = score(HAYSTACK[i], AREAS[i].id, q);
    if (rank >= 0) hits.push({ area: AREAS[i], rank, i });
    // The index is pre-sorted by severity, so an early exit would bias results
    // toward the worst-served rather than the best match. Scan it all: 1,395
    // string checks is well under a frame.
  }

  hits.sort((a, b) => a.rank - b.rank || a.i - b.i);
  return hits.slice(0, limit).map((h) => h.area);
}
